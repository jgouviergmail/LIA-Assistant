# Compagnon LIA (ESP32-S3) — plan d'exécution du firmware

> **Pour l'agent qui exécute :** exécuter ce plan tâche par tâche, INLINE, avec
> `superpowers:executing-plans` — jamais de sous-agent (règle du propriétaire). Chaque étape a une
> case `- [ ]` à cocher ; le **journal** en fin de document est la vérité de l'avancement. Si tu
> reprends ce chantier dans une autre session, lis d'abord la section **Reprendre**.

**But :** un firmware qui fait de la carte Waveshare ESP32-S3-Touch-AMOLED-1.8 le corps de LIA : deux
yeux blancs vivants sur fond noir, et une session Live direct ouverte par un bouton.

**Architecture :** projet ESP-IDF autonome dans `devices/companion/`. Le moteur des yeux
(`eyes_core`) est du C portable, testé sur PC et rejoué dans un navigateur. Le reste est découpé en
composants à une responsabilité (carte, écran, entrées, réseau, porte LIA, lien vocal, machine
d'états, système). Toute la logique Live reste dans LIA : l'appareil ouvre une session par la porte
`/assistant/live`, rejoint la salle LiveKit, relaie les appels d'outils et les échanges.

**Pile :** ESP-IDF 5.5.6 (C11), FreeRTOS, `esp_lcd` + CO5300, `esp_codec_dev` (ES8311),
`livekit/livekit` 0.3.12, `esp_http_client` + mbedTLS, cJSON, NVS.

**Spécification :** `docs/superpowers/specs/2026-12-15-companion-device-live-direct-design.md`
(§ 3 faits matériels, § 5.2 contrat de la porte, § 6 firmware, § 7 mesures préalables). Ce plan
l'exécute ; lire les deux. Le plan jumeau côté LIA :
`docs/superpowers/plans/2026-12-15-external-access-audio-direct-plan.md`.

---

## Contraintes globales

- **Aucun fichier de LIA n'est modifié par ce plan.** Tout vit sous `devices/companion/`.
- **Aucune action git.** En fin de tâche, lister les fichiers créés (le propriétaire indexe).
- **Secrets :** `config/user_config.h` est ignoré par `devices/companion/.gitignore` ; seul
  `user_config.example.h` est suivi, sans valeur réaliste (le scan de secrets de LIA refuse `lak_`
  suivi de 40 caractères).
- **Commentaires et documentation en anglais** ; chaque document a un jumeau français `*.fr.md`.
  Aucune donnée personnelle (réseau Wi-Fi, adresse, identifiant d'appareil) dans un fichier suivi.
- **Versions figées :** ESP-IDF `v5.5.6` dans `C:\Espressif\frameworks\esp-idf-v5.5.6` ;
  `livekit/livekit` `0.3.12` ; `espressif/esp_lcd_co5300` `2.2.0` ; les autres dépendances figées à
  leur première résolution, `dependencies.lock` suivi.
- **Sorties de compilation hors du dépôt :** `C:\Espressif\builds\lia-companion` (`idf.py -B`),
  `sdkconfig` compris.
- **Brochage et constantes matérielles :** spécification § 3, recopiés une seule fois dans le
  fichier de carte.
- **Flottants simple précision uniquement** dans le firmware (`-Wdouble-promotion`,
  `-fsingle-precision-constant` sur `eyes_core`) : l'ESP32-S3 n'a pas de double matériel.
- **Aucune allocation** dans les boucles de rendu et de capteurs ; tampons longue durée alloués une
  fois au démarrage.
- **Les yeux ne dépendent d'aucun module réseau** et démarrent avant eux.
- **Jamais d'image fixe sur la dalle AMOLED, développement compris** (consigne du propriétaire,
  15/12) : toute mire ou écran de diagnostic est bref (quelques secondes), peu lumineux, puis
  l'écran repasse au noir avec la luminosité à zéro, erreur comprise. À vérifier avant chaque
  écriture du firmware ; `serial_capture.py --reset` rejoue l'écran de démarrage.
- **Journaux :** jamais une clé, un jeton, ni un mot prononcé.
- **Preuve :** chaque tâche se termine par une preuve fraîche (sortie des tests PC, code de retour de
  la compilation, extrait du journal série). Ce que seul le propriétaire peut juger (le son, l'écho,
  le rendu sur la dalle) est écrit comme tel dans le compte rendu.
- **Mesurer avant de contourner** (spécification § 7) : stabilité du SDK, transcriptions, écho.

## Points d'attention

Cas que la spécification implique et qui mordraient à l'usage ; chacun a son test dans la tâche
qui porte le code.

1. Le Wi-Fi tombe en pleine session : la session se ferme proprement, les yeux vivent, retour au
   repos sans intervention (T11, test de la machine d'états).
2. La porte d'outils ne répond pas : l'agent reçoit la phrase de repli AVANT sa propre échéance
   (T8 et T11, test à horloge injectée).
3. L'appareil redémarre en pleine session : au démarrage suivant la session orpheline est close
   avant toute autre chose (T12).
4. Un périphérique manque ou ne répond plus (tactile, capteur de mouvement, codec) : le
   démarrage continue, la capacité est déclarée absente, rien ne plante (T1, T5).
5. Trente jours sans redémarrage : temps sur 64 bits, aucune dérive ni débordement, les yeux
   restent dans l'écran (T3, test accéléré).

## Carte des fichiers

```
devices/companion/
  CMakeLists.txt  sdkconfig.defaults  partitions.csv  dependencies.lock  .gitignore
  README.md  README.fr.md
  config/            user_config.example.h   user_settings.h   constants.h   (user_config.h : ignoré)
  main/              CMakeLists.txt  idf_component.yml  app_main.c  (showcase retiré le 16/12, demande du propriétaire)
  resources/         texts.json  (tous les textes, six langues : source de components/texts et des glyphes)
  components/
    app_config/      CMakeLists.txt                (expose config/ aux composants)
    eyes_core/       include/eyes/{eyes.h,eyes_types.h,eyes_spring.h,eyes_shape.h,eyes_outline.h,eyes_raster.h,eyes_sprites.h}
                     src/{eyes.c,director.c,scenes.c,expr_table.c,sprite.c,spring.c,shape.c,outline.c,raster.c,rng.c,eyes_internal.h}
    board/           include/board/board.h  priv_include/i2c_reg.h  src/i2c_reg.c
                     boards/waveshare_s3_amoled_1_8/{board_pins.h,board.c,io_expander.{c,h},pmu_axp2101.{c,h},
                       imu_qmi8658.{c,h},touch.{c,h},rtc_pcf85063.{c,h}}
    display_out/     include/display_out/{display_out.h,frame_plan.h,layer_dot.h,text.h,layer_notice.h,
                       layer_card.h,brightness.h}
                     src/{frame_plan.c,layer_dot.c,text.c,glyph_data.c (généré),layer_notice.c,layer_card.c,
                       brightness.c} (portables, testés sur PC)  port/display_out.c
    texts/           include/texts/{texts.h,texts_ids.h (généré)}  src/{texts.c,texts_data.c (généré),texts_internal.h}
    inputs/          include/inputs/{inputs.h,gesture.h,motion.h,buttons.h,sense.h}
                     src/{inputs.c,gesture.c,motion.c,buttons.c} (portables, testés sur PC)  port/sense.c
    net/             include/net/{net.h,http.h,wifi_policy.h,url_policy.h,daytime.h}
                     src/{wifi_policy.c,url_policy.c,daytime.c} (portables, testés sur PC)  port/{net.c,http.c}
    lia_client/      include/lia_client/lia_client.h  src/{lia_client.c,door_json.c}
    voice_link/      include/voice_link/voice_link.h  src/{voice_link_livekit.c,fish_protocol.c,audio_io.c}
    companion_app/   include/companion_app/{fsm.h,companion_app.h}  src/{fsm.c,companion_app.c,eye_mapping.c}
    sys/             include/sys/{event_bus.h,health.h,store.h}  src/…
  tools/             idf.ps1  host-image.ps1  host-test.ps1  serial_capture.py  glyphs/{bake_glyphs.py,bake.ps1}
                     sim/{sim_main.c,index.html,build.sh,build-web.ps1,check_wasm.py}   (sim/out/ : ignoré)
  tests/host/        run.sh  test.h  test_*.c  fixtures/*.json
  docs/              01-hardware.md … 07-architecture.md  (+ jumeaux .fr.md)
```

## Interfaces partagées (définies une fois, utilisées partout)

**Temps :** `uint64_t` microsecondes depuis le démarrage (`esp_timer_get_time`) ; sur PC, horloge
injectée.

**Moteur des yeux** (`eyes/eyes.h`) — structure allouée par l'appelant, aucune allocation :

```c
void eyes_config_default(eyes_config_t *cfg, int screen_w, int screen_h);   /* depuis constants.h */
void eyes_init(eyes_t *e, const eyes_config_t *cfg, uint32_t seed);
void eyes_set_state(eyes_t *e, eyes_state_t state);              /* couche conversation */
void eyes_post_event(eyes_t *e, const eyes_event_t *ev);         /* réactions : toucher, mouvement */
void eyes_feed(eyes_t *e, const eyes_inputs_t *in);              /* niveaux micro/voix, gravité, doigt */
void eyes_play_scene(eyes_t *e, eyes_scene_id_t scene);          /* aperçus et tests */
void eyes_update(eyes_t *e, uint32_t dt_us);                     /* physique + metteur en scène */
int  eyes_dirty_rects(const eyes_t *e, eyes_rect_t out[EYES_MAX_FRAME_RECTS]);   /* 5 au plus, pairs */
void eyes_render_band(const eyes_t *e, const eyes_rect_t *band, uint8_t *coverage, int stride);
void eyes_presented(eyes_t *e);
void eyes_get_status(const eyes_t *e, eyes_status_t *out);
eyes_zone_t eyes_zone_at(const eyes_t *e, float x, float y);     /* suit les yeux */
```

- **Un seul fil** possède un `eyes_t` et fait tous les appels : ce que d'autres tâches captent ou
  décident lui parvient par une file.
- `eyes_state_t` : `EYES_IDLE, EYES_CONNECTING, EYES_ATTENTIVE, EYES_HEARING, EYES_THINKING,
  EYES_LOOKUP_READING, EYES_LOOKUP_EXPLORING, EYES_LOOKUP_CALCULATING, EYES_LOOKUP_GENERIC,
  EYES_SPEAKING, EYES_ENDING, EYES_ERROR, EYES_SLEEP`.
- `eyes_event_t` : `kind` (`EYES_EV_TAP, _DOUBLE_TAP, _LONG_PRESS, _STROKE, _CIRCLE, _SHAKE,
  _PICKUP, _FREEFALL, _FACE_DOWN, _FACE_UP, _BUTTON`) et position `x, y`. La zone touchée
  (`EYES_ZONE_LEFT_EYE, _RIGHT_EYE, _BETWEEN, _ELSEWHERE`) est calculée par le moteur, là où sont
  les yeux à cet instant.
- Le répertoire (17 expressions, 27 scènes, 9 mouvements, ce que montre chaque état) est dans
  `src/expr_table.c` et `src/scenes.c` ; les réglages chiffrés sont tous dans `config/constants.h`.
- Le rendu produit une COUVERTURE 8 bits ; la conversion en RGB565 (blanc, teinte éventuelle) est
  celle de `display_out`, par une table gamma 2,2 (un bord à moitié couvert doit émettre la moitié
  de la lumière ; le simulateur fait de même).

**Couche d'affichage** (`display_out/layer.h`) : `dirty(ctx, out, max)` et
`render(ctx, band, rgb565_be, stride)` ; ordre fixe : visage, notice, point.

**Bus d'événements** (`sys/event_bus.h`) : `bool event_post(const app_event_t *ev)` (jamais
bloquant, compte les pertes), `bool event_wait(app_event_t *ev, uint32_t timeout_ms)`.

**Porte LIA** (`lia_client/lia_client.h`), contrat de la spécification § 5.2, JSON :

```c
typedef struct { char session_id[40]; char *credential; uint32_t connect_within_s;
                 uint32_t tool_timeout_s; uint32_t expires_in_s; uint16_t session_max_minutes;
                 uint16_t extension_minutes; uint16_t extension_prompt_s; uint16_t turn_text_max;
                 char lookup_failed_line[160]; } lia_session_t;
lia_err_t lia_start(const lia_start_req_t *req, lia_session_t *out);   /* POST /sessions */
lia_err_t lia_tool(const char *sid, const char *name, const char *args_json,
                   char *text, size_t text_len, bool *ok, lia_activity_t *activity);
lia_err_t lia_turn(const char *sid, const char *user_text, const char *assistant_text);
lia_err_t lia_extend(const char *sid, uint32_t *expires_in_s);
lia_err_t lia_end(const char *sid, lia_outcome_t outcome, const char *detail, const char *provider_conversation_id);
```

`lia_err_t` porte le code HTTP et le code `X-LIA-Error` (chaîne bornée) ; les refus connus ont une
notice et une expression (table dans `companion_app/eye_mapping.c`).

**Lien vocal** (`voice_link/voice_link.h`) — neutre vis-à-vis du transport :

```c
typedef struct {
    void (*on_ready)(void *ctx);
    void (*on_tool_call)(void *ctx, const char *call_id, const char *name, const char *args_json, uint32_t timeout_ms);
    void (*on_transcript)(void *ctx, voice_role_t role, const char *text, bool final);
    void (*on_closed)(void *ctx, voice_end_t reason, const char *provider_conversation_id);
    void *ctx;
} voice_link_callbacks_t;
esp_err_t voice_link_start(const char *credential_json, const voice_link_callbacks_t *cb);
esp_err_t voice_link_answer_tool(const char *call_id, const char *text);
esp_err_t voice_link_interrupt(void);
esp_err_t voice_link_stop(bool hangup);
void      voice_link_levels(uint8_t *mic_level, uint8_t *voice_level);   /* 0..255, lecture atomique */
```

**Carte** (`board/board.h`) : `board_init(board_caps_t *caps)` ne s'arrête jamais sur un
périphérique absent ; il remplit `caps` (`revision, expander, pmu, display, touch, imu, rtc, codec`).

---

## Phase 0 — Poste et appareil

### T0 — Outils, sauvegarde du firmware d'usine, enveloppe de compilation

**Fichiers :** créer `devices/companion/tools/idf.ps1`, `devices/companion/tools/serial_capture.py`,
`devices/companion/.gitignore`.

- [ ] Vérifier l'installation : `. C:\Espressif\frameworks\esp-idf-v5.5.6\export.ps1 ; idf.py --version`
  → `ESP-IDF v5.5.6`.
- [ ] Identifier la puce : `esptool.py --port COM8 flash_id` → ESP32-S3, flash 16 Mo ; noter la
  révision de silicium et la PSRAM.
- [ ] Sauvegarder le firmware d'usine AVANT toute écriture :
  `esptool.py --port COM8 --baud 921600 read_flash 0 0x1000000 <dossier de sauvegardes hors dépôt>\factory.bin`,
  puis son SHA-256. Attendu : 16 777 216 octets. La restauration est `write_flash 0 factory.bin`.
- [ ] `tools/idf.ps1` : charge `export.ps1`, lance
  `idf.py -C devices/companion -B C:\Espressif\builds\lia-companion -DSDKCONFIG=<build>\sdkconfig @args`.
- [ ] `tools/serial_capture.py --port COM8 --seconds N [--reset]` : lit le journal série sans
  terminal interactif (le moniteur d'IDF en exige un).
- [ ] `.gitignore` : `config/user_config.h`, `sdkconfig*` sauf `sdkconfig.defaults`,
  `managed_components/`, `build/`.

## Phase 1 — Des yeux vivants, sans réseau

### T1 — Squelette du projet, carte, écran noir

**Fichiers :** `CMakeLists.txt`, `sdkconfig.defaults`, `partitions.csv`, `main/*`,
`components/app_config/*`, `config/constants.h`, `config/user_config.example.h`,
`components/board/**`.

**Interfaces produites :** `board_init`, `board_panel()`, `board_panel_io()`,
`board_display_set_brightness(uint8_t)`, `board_i2c()`, `board_touch_read(...)`,
`board_imu_read(...)`, `board_button_boot()`, `board_button_pwr()`, `board_pmu_read(...)`.

- [ ] `sdkconfig.defaults` : cible `esp32s3`, flash 16 Mo QIO, PSRAM octale 80 MHz, 240 MHz,
  `FREERTOS_HZ=1000`, options LiveKit de son exemple `custom_hardware` (DTLS-SRTP, allocation
  mbedTLS externe, tampons WebSocket dynamiques), journal par USB-Serial-JTAG, chien de garde de
  tâches actif, panique = redémarrage.
- [ ] `partitions.csv` (16 Mo) : `nvs` 24 K, `otadata`, `phy_init`, `ota_0` 6 M, `ota_1` 6 M,
  `coredump` 64 K.
- [ ] Carte : rail ALDO1 à 3,3 V ; bus I2C 400 kHz ; expandeur (EXIO0/1/2 bas puis haut) ;
  détection de révision (0x15 → V2, décalage X 16 ; 0x38 → V1) ; panneau CO5300 en QSPI à 40 MHz
  avec la séquence d'initialisation de l'exemple Waveshare ; luminosité par la commande 0x51.
- [ ] Preuve sur l'appareil : compilation code 0 ; journal série montrant la révision détectée, les
  capacités, la mémoire libre (interne et PSRAM) ; écran noir, puis une mire de quatre rectangles
  blancs aux coins (vérifie le décalage V2 et l'alignement pair). **Au propriétaire :** confirmer
  que les quatre coins sont visibles et nets.
- [ ] Point d'attention 4 : débrancher logiquement un périphérique (adresse I2C fausse en
  constante de test) → le démarrage continue, la capacité est `false`.

### T2 — `eyes_core` : modèle, ressorts, formes, rendu par bandes

**Fichiers :** `components/eyes_core/**`, `tests/host/{run.sh,test.h,test_spring.c,test_shape.c,test_raster.c}`,
`tools/host-test.ps1`.

- [ ] Tests PC d'abord (`tools/host-test.ps1` : conteneur `gcc`, `-std=c11 -Wall -Wextra -Werror
  -Wdouble-promotion`) :
  - `test_spring` : un ressort part de 0 vers 1, dépasse au plus de la valeur du réglage, se pose à
    ±0,001 en moins de 600 ms ; stable pour tout `dt` de 1 à 33 ms.
  - `test_shape` : pour un œil ouvert, la largeur de chaque ligne est symétrique ; paupière
    fermée → aucune travée ; paupière inférieure courbée → deux travées par ligne dans la zone de
    l'arche.
  - `test_raster` : la somme de couverture d'un rectangle arrondi vaut son aire analytique à 0,5 %
    près ; **tout pixel qui change entre deux images est dans un rectangle déclaré modifié**
    (comparaison plein écran sur 2 000 images tirées au hasard) ; tout rectangle est aligné sur des
    pairs et dans l'écran 368 × 448.
- [ ] Implémenter : ressort semi-implicite à sous-pas de 4 ms ; forme par ligne (rectangle arrondi,
  paupière haute inclinée, paupière basse courbe, une ou deux travées) ; rendu avec quatre
  sous-lignes par ligne et couverture fractionnaire aux bords.
- [ ] Preuve : sortie des tests, `ALL PASSED`.

### T3 — `eyes_core` : expressions, gags, metteur en scène ; simulateur

**Fichiers :** `src/{expr_table.c,gags.c,director.c,sprite.c}`, `tests/host/{test_director.c,test_longrun.c}`,
`tools/sim/*`.

- [ ] Tests PC :
  - `test_director` : au repos, un clignement toutes les 2 à 6 s, décalé de 25 à 40 ms entre les
    yeux ; aucune scène de repos jouée deux fois de suite ; une réaction préempte une scène, un
    état de conversation préempte le repos ; `EV_SHAKE` → vertige pendant 3 s puis retour.
  - `test_longrun` (point d'attention 5) : 30 jours simulés par pas de 16,7 ms accélérés ; les yeux
    restent dans l'écran, aucune valeur non finie, la dérive anti-marquage reste dans ±6 px.
- [ ] Tables : expressions (`neutral, happy, curious, suspicious, angry, sad, surprised, sleepy,
  attentive, thinking`), gags (`laugh, dizzy, love, panic, wink_left, wink_right`), masques de
  formes générés une fois (cœur, spirale, goutte).
- [ ] Simulateur : le même code C compilé pour le navigateur (clang, cible WebAssembly, dans
  l'image des tests), page à fichier unique : la souris est le doigt, des boutons pour chaque
  état, geste et scène, des curseurs pour les niveaux micro et voix et l'inclinaison.
- [ ] Preuve : tests verts ; page publiée en privé pour le propriétaire. **Au propriétaire :**
  valider ou corriger les expressions AVANT le passage sur la dalle.

### T4 — `display_out` : tâche de rendu, couches, cadence

**Fichiers :** `components/display_out/**`, `main/app_main.c`.

- [x] Tâche `render` sur le cœur 1, à 60 Hz (`vTaskDelayUntil`) : `eyes_update`, rectangles
  modifiés, fusion, découpe en bandes de 16 lignes, deux tampons DMA internes en alternance,
  attente de fin de transfert avant réemploi. Rien n'est envoyé quand rien ne bouge.
- [x] Mesure intégrée : histogramme du temps par image, images tardives, octets envoyés par
  seconde ; journalisé toutes les 60 s.
- [x] Preuve sur l'appareil : yeux vivants au repos ; journal : temps moyen par image ≤ 4 ms, aucune
  image tardive sur 5 minutes. **Au propriétaire :** fluidité, netteté des bords, déchirement
  éventuel sur les saccades rapides.

### T5 — `inputs` : tactile, gestes, mouvement, boutons

**Fichiers :** `components/inputs/**`, `components/board/boards/waveshare_s3_amoled_1_8/{touch,imu_qmi8658}.{c,h}`,
`tests/host/{test_gesture.c,test_motion.c,test_buttons.c}`.

- [x] Tests PC sur traces enregistrées (tableaux d'échantillons horodatés) :
  - gestes : tape (< 250 ms, < 16 px), double tape (< 350 ms), appui long (≥ 700 ms), caresse
    lente, cercle (≥ 300° cumulés) ; la zone suit la position courante des yeux.
  - mouvement : secousse (énergie haute fréquence avec changements de signe), inclinaison filtrée,
    prise en main après repos, chute libre (norme < 0,35 g pendant 120 ms), face contre table
    (2 s).
  - boutons : anti-rebond 30 ms, court < 600 ms, long ≥ 2 000 ms (BOOT : 700 ms).
- [x] Tâche `sense` : seule à parler au bus I2C en régime établi (tactile sur interruption GPIO 21,
  mouvement à 100 Hz, bouton PWR par l'expandeur à 50 Hz ; l'alimentation à 1 Hz attend la
  batterie, voir le journal).
- [x] Réactions câblées vers `eyes_post_event` / `eyes_feed` (suivi du doigt, clin d'œil, agacement
  après des tapes répétées, plaisir, vertige, compensation d'inclinaison, surprise, panique,
  sommeil face contre table).
- [x] Preuve : tests verts ; sur l'appareil, journal des événements reconnus pendant une séquence
  dictée au propriétaire. **Au propriétaire :** justesse des réactions.

### T6 — Point d'état, notices, carte d'état, protection de l'écran, veille

**Fichiers :** `display_out/src/{layer_dot.c,layer_notice.c,layer_card.c,glyphs.c}`,
`tools/glyphs/bake_glyphs.py`, `config/constants.h`.

- [x] Point : 10 px, haut droite dans la zone sûre du coin arrondi, vert (écoute) ou rouge, atténué,
  respirant, déplacé de quelques pixels chaque minute.
- [x] Notices : jeu de glyphes cuit à la compilation ~~pour la langue configurée~~ pour les six
  langues (décision du 16/12, journal) ; chaînes dans une table par langue (fr, en, de, es, it,
  zh) ; affichage 2 s puis fondu.
- [x] Carte d'état (PWR court) : Wi-Fi, LIA, dernière session, alimentation, version, pendant 5 s
  (Wi-Fi, LIA et session affichent un tiret jusqu'à T7, T8 et T11).
- [x] Protection : dérive lente du visage, luminosité par état (actif, repos, veille) sous un
  plafond, veille après un long repos ~~ou aux heures de nuit~~ (heures de nuit reportées en T7,
  qui apporte l'heure), réveil par toucher, mouvement ou bouton.
- [x] Preuve : test PC du déplacement du point (reste dans la zone sûre, change chaque minute) ;
  sur l'appareil, capture du journal des changements de luminosité. **Au propriétaire :** lisibilité
  (en attente).

## Phase 2 — Réseau et LIA

### T7 — `net` et fichiers de configuration

**Fichiers :** `components/net/**`, `config/user_config.example.h`, `config/constants.h`.

- [x] `user_config.example.h` : trois réseaux Wi-Fi par priorité, `LIA_API_BASE_URL`,
  `LIA_DEVICE_KEY`, `LIA_DISCUSSION`, langue, fuseau, volume, gain
  du micro, plafond de luminosité, heures de nuit, autorité de certification privée optionnelle,
  autorisation explicite du HTTP en clair sur réseau local.
- [x] Wi-Fi : balayage, choix du réseau visible de plus haute priorité, reconnexion avec attente
  croissante, retour vers un réseau préféré seulement au repos. Test PC de la politique de choix
  (fonction pure : liste vue × configuration → réseau).
- [x] Heure : lue de l'horloge temps réel au démarrage, corrigée par NTP, réécrite dans l'horloge.
- [x] Client HTTP : TLS vérifié par le magasin de certificats, connexion maintenue ouverte, réponses
  bornées, délais par appel.
- [x] Heures de nuit (reportées de T6) : yeux endormis et écran au plus bas, réveil d'une minute
  par toucher, mouvement ou bouton.
- [x] Preuve sur l'appareil : connexion, heure exacte, `GET {base}/config` (route publique) en
  moins d'une seconde à la deuxième requête sur la même connexion.
- [x] (Demande du propriétaire, 16/12) Barre de volume tactile sur la carte d'état.

### T8 — `lia_client` : la porte

**Dépend de :** plan LIA, tâches L1 à L5 (porte disponible sur l'instance de développement).

**Fichiers :** `components/lia_client/**`, `tests/host/{test_door_json.c,fixtures/door_*.json}`.

- [x] Tests PC sur réponses enregistrées : lecture de l'ouverture (tous les champs de
  `lia_session_t`), d'un résultat d'outil avec et sans `activity`, de chaque refus (code HTTP +
  `X-LIA-Error`), d'une réponse tronquée ou trop grande (refusée proprement, jamais de dépassement).
- [x] Implémenter les cinq appels ; l'appel d'outil a la priorité sur les tours ; les tours en
  attente (16 au plus) sont vidés avant la clôture.
- [x] Point d'attention 2 : échéance = attente de l'agent moins une marge ; à l'échéance la phrase
  de repli est rendue.
- [x] Preuve : tests verts ; sur l'appareil contre l'instance de développement : ouverture puis
  clôture d'une session réelle (aucune salle rejointe : non facturée). Faite contre la PROD, au
  choix du propriétaire (journal du 16/12, 17 h 20).

## Phase 3 — Voix

### T9 — Mesures préalables sur l'appareil

Aucun code durable : trois mesures qui décident de la suite (spécification § 7).

- [x] LiveKit nu : rejoindre une salle de l'agent avec un jeton obtenu par la porte ; journal
  d'état de la connexion ; mémoire libre avant, pendant, après. Les 20 cycles
  connexion-déconnexion (facturés) sont reportés à T13, au choix du propriétaire (journal du
  16/12, vers 18 h 55).
- [x] Transcriptions : enregistré sur une vraie conversation (journal du 16/12, vers 18 h 55).
  Ruling : regroupement simple, sans correctif du SDK — la personne arrive en flux courts
  successifs (mises à jour d'un même énoncé), l'agent en un flux par réponse ; la dernière version
  de la personne vaut jusqu'à ce que l'agent réponde — coût si faux : un tour mal découpé dans
  l'historique de LIA, revu à la session de validation de T10.
- [x] Écho : mesuré (journaux du 16/12, de 18 h 30 à 19 h 55). Le propriétaire veut l'interruption
  à la voix dans les deux sens : l'alternat est écarté ; la double parole tient (voix 20 dB et
  plus au-dessus de l'écho résiduel). Le jugement de l'oreille viendra avec la session de
  validation de T10.

### T10 — `voice_link` et audio

**Fichiers :** `components/voice_link/**`, `tests/host/{test_fish_protocol.c,fixtures/agent_event_*.json}`.

- [ ] Tests PC du protocole (fonctions pures) : lecture du jeton de session, de
  `client_tool.call`, `session.ended`, `error` ; écriture de `client_tool.result`,
  `user.activity`, `user.interrupt`, `user.hangup`, `client.audio_ready` ; un `type` inconnu est
  ignoré ; un résultat de plus de 60 Ko est remplacé par une erreur courte.
- [ ] Audio : 16 kHz mono, Opus ; capture avec annulation d'écho (ou porte semi-duplex selon T9) ;
  niveaux micro et voix exposés ; amplificateur actif pendant la session seulement.
- [ ] Salle créée et détruite à chaque session ; `user.activity` toutes les 2 s ; absence d'agent
  après 15 s → fermeture `connection_lost`.
- [ ] Preuve : tests verts ; sur l'appareil, une conversation réelle avec une consultation.
  **Au propriétaire :** qualité du son, latence ressentie, écho.

Découpage décidé le 16/12 au soir (après T9), dans l'ordre :
1. `board_audio` : préamplificateur réglable (le pilote le remet à 30 dB à chaque mise en marche
   du codec, `es8311_start`), gains 15 dB analogiques + 18 dB numériques.
2. Source de capture propre (`voice_capture`, interface `esp_capture`) : AFE « communication,
   économique, réduction de bruit », gain après l'annulation d'écho, niveau du micro exposé ;
   AFE créé et détruit dans une tâche à pile interne (comme Espressif), alimentée par une tâche
   à pile en PSRAM (4 Ko débordent).
3. Banc gratuit : la source seule, le propriétaire parlant (régler le gain de sortie), et
   l'effet sur les yeux (images en retard) sans salle.
4. `voice_link` (port) : médias une fois (`livekit_system_init` d'abord), salle créée et détruite
   à chaque session, messages de l'agent, « audio prêt » à l'arrivée de l'agent, activité toutes
   les 2 s, absence d'agent 15 s → `connection_lost`, envois depuis la seule tâche du lien,
   placement des tâches du SDK (cœurs, priorités) pour épargner l'affichage (priorité 6, cœur 1,
   où le SDK met l'encodeur Opus, 10, et ses pairs, 18).
5. Mémoire interne : plancher mesuré à 7,8 Ko pendant la connexion du 16/12 ; trouver les gros
   consommateurs et tenir un plancher (cible : 30 Ko au moins).
6. Session facturée de validation (accord du propriétaire) ; puis retrait de `livekit_trial`.

**Décision du 17/12 (le propriétaire) : semi-duplex pour l'instant**, la « porte semi-duplex »
prévue ci-dessus en option : pas d'annulation d'écho (le processeur ne la porte pas à côté des
yeux, mesuré en quatre sessions facturées), le micro fermé pendant que la voix de l'agent sonne,
la parole reprise d'un toucher sur l'écran. Conception, mesures et version livrée : journal du
17/12 (1 h 30-3 h).

### T11 — `companion_app` : machine d'états de l'écoute

**Fichiers :** `components/companion_app/**`, `tests/host/test_fsm.c`.

- [ ] Tests PC à horloge injectée et effets simulés :
  - bouton → ouverture → prêt → point vert seulement quand le micro est réellement publié ;
  - 300 s sans parole et sans consultation en cours → clôture `idle_timeout` ;
  - plafond borné atteint → clôture `expired` ; plafond roulant → `extend` avant l'échéance ;
  - point d'attention 1 : Wi-Fi perdu pendant une consultation → clôture locale, retour au repos,
    notice ;
  - point d'attention 2 : porte muette → phrase de repli rendue avant l'échéance de l'agent ;
  - session reprise ailleurs (`session_not_found`) → fin locale, notice ;
  - appui pendant la connexion → annulation propre ;
  - chaque refus de l'ouverture → sa notice et son expression.
- [ ] Table états → yeux (`eye_mapping.c`) : connexion, attention, écoute (niveau micro), réflexion,
  consultation selon la famille d'activité, parole (niveau voix), fin, erreur.
- [ ] Preuve : tests verts ; sur l'appareil, le parcours complet au bouton.

Découpage décidé le 16/12 au soir (T10 attendant le propriétaire pour sa preuve), dans l'ordre :
1. `listening` (pur, tests PC à horloge injectée) : phases repos, ouverture, jonction, en
   direct, clôture ; événements (bouton, porte ouverte ou refusée, lien prêt ou fini, consultation
   demandée ou rendue, parole entendue, prolongation, fin rendue, réseau perdu, session reprise
   ailleurs, battement) ; actions (ouvrir, rejoindre, quitter, prolonger, clore avec son issue,
   point vert ou rouge, avis). Plafond borné → `expired` ; plafond glissant → prolongation
   `extension_prompt_s` avant l'échéance ; 300 s sans parole ni consultation → `idle_timeout` ;
   bouton pendant l'ouverture → clôture dès l'ouverture rendue (la porte refuse une fin pendant
   l'ouverture).
2. `refusals` (pur) : code `X-LIA-Error` et statut → famille d'avis (injoignable, clé refusée,
   Fish Audio non connecté, déjà en conversation, trop d'essais, agent à configurer, session
   reprise ailleurs, autre) ; nouveaux textes dans `resources/texts.json`, glyphes recuits.
3. `eye_mapping` (pur) : phase, consultation et sa famille, niveaux micro et voix → état des
   yeux (connexion, attention, écoute, réflexion, consultation par famille, parole, fin, erreur).
4. `companion_app` (port) : une tâche et sa file ; relie le bouton, l'état du réseau, la porte
   (`lia_client`), le lien (`voice_link`) et l'affichage ; remplace `toggle_listening`.

## Phase 4 — Tenue

### T12 — Résilience

**Fichiers :** `components/sys/**`, `main/app_main.c`, `tests/host/test_store.c`.

- [x] Chien de garde sur chaque tâche longue ; panique → redémarrage ; trois plantages précoces de
  suite → mode sans réseau ni audio, yeux vivants, notice.
- [x] Mémoire : seuils sur la mémoire interne libre et le plus grand bloc ; sous le seuil et au
  repos → redémarrage propre ; redémarrage d'entretien nocturne (constante). Fait le 17/12 au
  soir (`sys/upkeep`), voir le journal.
- [x] Point d'attention 3 : identifiant de session gardé en mémoire flash pendant sa vie ; au
  démarrage, session orpheline close d'abord (test PC du magasin et de la séquence).
- [ ] Alimentation : état de charge lu ; batterie faible → yeux fatigués et notice ; critique →
  animation d'adieu puis extinction par le gestionnaire d'alimentation. **Différé** (décision du
  propriétaire : « secteur d'abord, batterie plus tard »).

### T13 — Endurance et mesures

Décision du propriétaire (17/12) : il utilise l'appareil au quotidien et revient en cas de
problème ; le plan d'action est prêt, enrichi de ce que la journée a appris (quatre fils,
reconnexion Gemini, prolongation, plafond, fragmentation de la RAM interne après LiveKit,
gyroscope) : [plan qualité et d'endurance](../../technical/COMPANION_QUALITY.md).

- [ ] 100 cycles de session avec la dérive mémoire relevée ; 24 h au repos ; histogramme du temps
  par image en session ; latence d'une consultation (appel de l'agent → réponse rendue).
- [ ] Compte rendu chiffré ; ce qui dépasse un budget devient une tâche, pas une note.

### T14 — Documentation et procédures

**Fichiers :** `devices/companion/README.md`, `docs/01-hardware.md` … `07-architecture.md`, jumeaux
`.fr.md`.

- [x] Modèle et révisions de la carte ; prérequis Windows (les commandes réellement jouées en T0) ;
  réglage côté LIA (section Audio Direct, connecteur Fish Audio, discussion) ; configuration ;
  compilation, écriture, journal série ; dépannage et restauration du firmware d'usine ;
  architecture.
- [x] Vérifier que les audits de documentation de LIA ne relèvent rien
  (`doc_audit.py`, `doc_language.py` avec `--include-unstaged`).
- Fait le 17/12 (voir le journal) aux standards de l'application, en anglais seulement :
  [guide](../../guides/GUIDE_COMPANION_DEVICE.md), [architecture](../../technical/COMPANION_FIRMWARE.md),
  [qualité](../../technical/COMPANION_QUALITY.md), `devices/companion/README.md`.

---

## Reprendre

1. Lire la spécification, puis le journal ci-dessous.
2. Vérifier l'appareil : port série (COM8 le 15/12), `tools/idf.ps1 --version`.
3. Ne jamais écrire sur la flash sans que la sauvegarde d'usine de T0 existe.
4. Si `idf.py` s'arrête sur « Une stratégie de contrôle d'application a bloqué ce fichier » :
   c'est Windows (Smart App Control), pas le projet ; voir le journal du 15/12 et ne rien
   contourner.

## Journal

- 2026-12-15 — plan écrit. Appareil vu sur COM8 (USB JTAG/série).
- 2026-12-15 — **Décision :** ni branche ni commit (règle du propriétaire : aucune action git, travail
  dans l'arbre de `main`, non indexé) ; ce journal est le registre d'avancement. Coût si faux : nul,
  le propriétaire indexe quand il veut.
- 2026-12-15 — **T0 fait.** ESP-IDF 5.5.6 installé (`C:\Espressif\frameworks\esp-idf-v5.5.6`,
  outils 5,2 Go dans `%USERPROFILE%\.espressif`) ; `idf.py --version` → `ESP-IDF v5.5.6`.
  **Piège :** `install.ps1` et `idf.py` refusent de tourner lancés depuis Git Bash (variable
  `MSYSTEM`) : toujours PowerShell natif ; `tools/idf.ps1` retire la variable.
  Puce : ESP32-S3 (QFN56) révision v0.2, PSRAM embarquée 8 Mo, flash 16 Mo quad, quartz 40 MHz.
  Firmware d'usine sauvegardé : `%USERPROFILE%\LIA-sauvegardes\companion\factory-2026-12-15.bin`,
  16 777 216 octets, SHA-256 `CA8F7F7967E1069444566CE9314FF3EC7C748B50B4B794DD852CD0CA91675FBA`
  (lecture en 209 s). Fichiers : `.gitignore`, `tools/idf.ps1`, `tools/serial_capture.py`.
- 2026-12-15 — **T1 en cours.** Écrits : `CMakeLists.txt`, `sdkconfig.defaults`, `partitions.csv`,
  `config/constants.h`, `components/app_config`, `components/board` (interface, aides I2C,
  expandeur, alimentation, écran), `main` (point d'entrée, mire). **Décision :** l'expandeur et le
  gestionnaire d'alimentation sont pilotés par registres (quelques lignes) plutôt que par une
  dépendance de plus ; seul le rail ALDO1 est touché, aucun autre rail n'est coupé. Coût si faux :
  une consommation au repos non optimisée, à mesurer avec la batterie.
- 2026-12-15 — **T1 fait, sauf le regard du propriétaire.** Compilation code 0, aucun
  avertissement, binaire 263 Ko. Journal série : `revision=v2 expander=1 pmu=1 display=1 touch=1
  imu=1 rtc=1 codec=1`, mémoire interne libre 310 Ko (plus grand bloc 250 Ko), PSRAM libre 8,38 Mo,
  mire `ESP_OK`. **Corrections en route :** `tools/idf.ps1` sans bloc `param` (PowerShell prenait
  `-p` pour un paramètre commun) ; commande 0x3A retirée de la séquence d'initialisation (le pilote
  la pose lui-même, d'où un avertissement) ; version du firmware propre (`PROJECT_VER 0.1.0`, sinon
  IDF prenait l'étiquette git de LIA). **Consigne du propriétaire en cours de tâche :** la mire
  restait fixe à 70 % ; elle dure maintenant 3 s à 20 % puis l'écran est noir et éteint
  (`boot_pattern_show`, constantes `BOOT_PATTERN_*`). **Reste au propriétaire :** confirmer au
  prochain démarrage que le cadre blanc est complet sur les quatre côtés (décalage V2). Le point
  d'attention 4 (périphérique absent) reste à jouer.
- 2026-12-15 — **Réponses du propriétaire (15 h 03) :** cadre de la mire « parfait » sur les
  quatre côtés → T1 clos, le décalage X de 16 de la V2 est le bon. Carte microSD : « n'en tiens pas
  compte » → aucun journal SD dans cette version (le dernier point de T12 tombe ; OD8 tranché).
- 2026-12-15 — **T2 fait.** Image Docker `lia-companion-host:1` (Alpine 3.22 : gcc pour les tests,
  clang/wasi pour le simulateur), `tools/host-test.ps1`, `tests/host/{run.sh,test.h}`. Rouge vu
  (fonctions vides : 305 échecs sur les formes, 16 sur le ressort), puis vert : `test_raster` 18
  vérifications, `test_shape` 875, `test_spring` 25, `ALL PASSED (3 test files)`, code 0.
  **Décision :** le ressort utilise la solution exacte de l'oscillateur amorti, pas un intégrateur
  à sous-pas : le test d'indépendance à la cadence échouait (rebond amorti de 11 % à 4 ms de pas).
  **Décision :** la fermeture de la paupière haute se mesure à son coin le PLUS HAUT et
  l'inclinaison abaisse l'autre côté, pour qu'une paupière inclinée se ferme sans saut. **Décision :**
  T2 livre la couche basse (`eyes_spring`, `eyes_shape`, `eyes_raster`) ; la façade `eyes_t` de la
  section « Interfaces partagées » arrive avec le metteur en scène en T3.
- 2026-12-15 — **T3 fait, sauf le regard du propriétaire sur les expressions.** Moteur complet :
  `eyes.c` (sens, ressorts, géométrie, rectangles modifiés), `director.c` (scènes, clignements,
  regard, sommeil, événements), `scenes.c` (27 scènes, 9 mouvements, ce que montre chacun des 13
  états), `expr_table.c` (17 expressions), `sprite.c` (cœur, spirale, goutte : masques générés
  par règle), `rng.c`. Rouge vu sur les fonctions vides (105 échecs metteur en scène, 11 formes,
  2 endurance), puis vert : `test_director` 415 vérifications, `test_longrun` 9 (30 jours simulés
  puis 2 h à la cadence réelle), `test_raster` 18, `test_shape` 875, `test_spring` 27,
  `test_sprite` 40, `ALL PASSED (6 test files)`, code 0, 21 s. **Épreuve par mutations** (hors
  dépôt, sur une copie) : 49 lignes cassées une à une, 49 détectées ; elle a révélé trois
  faiblesses de tests, corrigées (une valeur invalide « collante » masquée par une réaction, la
  marge de sécurité de l'écran jamais atteinte, une scène interne offerte à l'appelant).
  Le code compile sans avertissement sur trois compilateurs : gcc (tests), clang (WebAssembly,
  qui n'a pas l'option transformant une constante sans `f` en flottant) et
  `xtensa-esp32s3-elf-gcc` 14.2 (les 9 fichiers, `-Wall -Wextra -Werror -Wdouble-promotion
  -Wfloat-conversion`).
  **Mesures :** au repos, 66 % des images n'ont rien à envoyer ; le moteur coûte 61 µs par image
  sur PC (mise à jour + rendu des rectangles modifiés) ; quand les deux yeux bougent, une image
  envoie environ 70 ko, soit 3,5 ms de liaison (40 MHz × 4 lignes = 20 Mo/s) ; pendant que LIA
  parle, 4,2 Mo/s (21 % de la liaison). **À mesurer en T4 :** si le rendu pèse, une image
  fantôme en mémoire permettrait de n'envoyer que les colonnes réellement modifiées.
  **Décisions :** (1) le moteur ne garde AUCUNE horloge absolue : phases bouclées et âges
  plafonnés, donc rien ne peut déborder (plus simple que le temps sur 64 bits prévu) ; (2) une
  inclinaison est rattrapée par le regard puis OUBLIÉE en 2,5 s (`EYES_TILT_ADAPT_MS`), et la
  posture trouvée au démarrage n'est pas une inclinaison : l'appareil peut être posé debout,
  couché ou sur un support penché sans regard de travers permanent ; (3) la zone d'un toucher est
  calculée par le moteur, là où sont les yeux à cet instant, la marge de tolérance étant du côté
  extérieur seulement (l'espace entre les yeux garde sa largeur) ; (4) un état `EYES_SLEEP`
  demandé par l'application n'est pas réveillé par un événement (c'est l'application qui décide),
  alors qu'un assoupissement au repos l'est ; (5) un mouvement scripté (bond, hochement) passe par
  un ressort propre : arrêté en cours de course, il revient sans à-coup (test rouge puis vert) ;
  (6) le simulateur redessine UNIQUEMENT les rectangles déclarés modifiés, comme le fera
  l'appareil : un oubli s'y verrait en traînée ; (7) le masque « aucune forme » n'est pas stocké
  (9 ko de RAM gagnés). Coût si faux pour chacune : un réglage à reprendre, aucun format figé.
  **Simulateur :** `tools/sim/build-web.ps1` → `tools/sim/out/companion-sim.html` (84 ko, un seul
  fichier, s'ouvre d'un double clic ; module WebAssembly de 37 ko sans aucun import). Vu une fois
  dans un navigateur (bureau 1280 px et téléphone 390 px) : rendu correct, aucun défilement
  horizontal, aucune erreur de console. **Reste au propriétaire :** valider ou corriger les
  expressions et les scènes dans le simulateur avant le passage sur la dalle.
- 2026-12-15 — **BLOCAGE du poste, hors de ce chantier.** Depuis 15 h 26, le contrôle
  intelligent des applications de Windows (Smart App Control, `VerifiedAndReputablePolicyState`
  = 1, stratégie `{0283ac0f-fff1-49ae-ada1-8a933130cad6}`) refuse des programmes non signés :
  214 blocages au journal `Microsoft-Windows-CodeIntegrity/Operational` (événement 3077) en
  quarante minutes, dont `ruff.exe` et `black` du venv de LIA, `pnpm.exe`, la bibliothèque HTTPS
  de git, ComfyUI, et pour ce chantier `openocd.exe` puis `_pydantic_core` de l'environnement
  Python d'ESP-IDF. Conséquence : `idf.py` ne démarre plus (« Une stratégie de contrôle
  d'application a bloqué ce fichier ») ; ni compilation complète ni écriture sur l'appareil
  depuis ce poste tant que ce contrôle est actif. Rien n'a été contourné : c'est une protection
  du poste, la décision est au propriétaire. Les tests PC et le simulateur passent par Docker et
  ne sont pas touchés ; le compilateur de la cible, lui, s'exécute encore (d'où la vérification
  des 9 fichiers ci-dessus). **T4 et la suite sur l'appareil attendent cette décision.**
- 2026-12-15 — **Blocage levé : le propriétaire a désactivé le contrôle intelligent.** `idf.py`
  refonctionne (compilation code 0, écriture « Hash of data verified »).
- 2026-12-15 — **T4, première version.** `components/display_out` : tâche de rendu sur le cœur 1,
  horaire absolu à 60 Hz (`esp_timer`), fusion des rectangles qui se chevauchent, bandes au budget
  d'un transfert (`frame_plan.c`, portable, testé sur PC), deux tampons DMA en alternance, palette
  couverture → RGB565 en gamma 2,2 (gris neutre), fondu de luminosité (70 % éveillé, 12 %
  endormi), chien de garde, statistiques toutes les 60 s ; les autres tâches passent par une file
  de commandes et une boîte d'une place pour les mesures. `main/showcase.c` (aide de mise au point,
  retirée en T11) : BOOT court = état suivant, long = réaction suivante. Premier passage sur la
  dalle (ancien moteur) : 3,0 ms par image en moyenne, 12,2 ms au plus long, aucune image tardive
  sur 60 s, 1,3 Mo/s envoyés.
- 2026-12-15 — **Retour du propriétaire sur le rendu** (sur la dalle et dans le simulateur) :
  « globalement satisfaisant », mais (1) les paupières du bas, « pour tous les usages », ne sont
  pas naturelles ; (2) les déplacements et variations rapides doivent être plus fluides, parfois
  moins rapides ; (3) certains états sont trop proches ; (4) « consultation : recherche » et
  « consultation : calcul » sont à retravailler, « symptomatiques de ce qui ne va pas en
  général » ; (5) jouer davantage sur les dimensions des yeux ; (6) un léger halo/flou sur le
  contour pour des bords moins découpés. « Travailler plus le naturel, le réalisme, la fluidité. »
- 2026-12-15 — **Reprise du rendu, faite.** (a) **Le contour est la forme floutée** : lue colonne
  par colonne, coins arrondis par un disque qui roule dans la forme, puis floutée exactement le
  long de chaque colonne (courbe en S du flou) et par une moyenne pondérée des colonnes voisines en
  travers ; même halo partout, côtés, coins et paupières ; aucune lumière ajoutée ni perdue ;
  douceur 4,5 px (0,36 mm sur la dalle). Écart à un flou parfaitement rond : 9 à 15 niveaux sur
  255 au pire. Le dessin rapide, en nombres entiers, reste à 2 niveaux de sa définition écrite en
  clair (test). Les formes des gags ont le même bord (3,0 px de 10 à 90 %). (b) **Paupières** :
  celle du haut, abaissée, est un arc ; celle du bas est une demi-lune pour sourire, plate pour une
  moue, ou courbée dans l'autre sens pour plisser (les yeux concentrés sont des amandes) ; plus
  d'arc plus étroit que l'œil, qui faisait une encoche. Un clignement ferme sur un trait de 6 px
  qui pend un peu, jamais sur rien ; 15 % des clignements s'arrêtent à 60 %. (c) **Vie** :
  micro-saccades entre deux mouvements du regard ; paupières qui suivent le regard ; second œil en
  retard de 30 ms dans un changement de visage ; mouvements scriptés qui naissent et meurent en
  180 ms ; regard qui glisse lentement dans la rêverie et la somnolence ; yeux écrasés à la
  réception d'un bond ; hochements d'écoute pendant que la personne parle, par-dessus le visage
  d'écoute ; sourire et petit sursaut des yeux sur les moments forts de la voix de LIA. (d)
  **États** : deux expressions de plus (écoute, attente), tailles plus marquées, boucles plus
  lentes : connexion en balancier, réflexion d'un côté puis de l'autre, recherche = regards tenus
  loin à gauche puis à droite puis plus bas en glissant, calcul = regard haut qui avance à petits
  pas le long d'une ligne puis la relit ; un test exige que les 13 états se distinguent deux à
  deux. (e) **Aide de mise au point** : au démarrage, les états défilent seuls (9 s chacun, une
  réaction toutes les 3 s au repos) jusqu'au premier appui sur BOOT.
  **Tests PC** : 8 fichiers (dont `test_outline.c`, `test_frame_plan.c`), tous verts.
  **Décisions :** (1) le halo est un vrai flou de la forme (séparable), pas le produit d'un fondu
  vertical et d'un fondu horizontal : mesuré, le produit assombrissait le raccord entre le côté et
  le coin de 68 niveaux sur 255 ; (2) le contour reste au pixel et la forme est relue au milieu de
  chaque colonne, moins ce que l'arrondi a retiré : un contour au demi-pixel donnait un résultat
  voisin pour quatre fois le coût de l'arrondi (mesuré : 1,7 ms de préparation par image, 13,4 ms
  au pire) ; (3) le second œil est décalé dans le temps, côté tiré au sort, plutôt que ralenti :
  un ressort plus lent de 6 % ne faisait que 0,2 px d'écart ; (4) une image n'attend plus la fin
  de son dernier transfert : il part pendant que la tâche dort (l'image suivante écrit d'abord dans
  l'autre tampon) ; (5) dessin en nombres entiers, conversion en pixels par blocs noirs et blancs,
  préparation une fois par image et seulement pour l'œil qui a changé : 9,4 ms → 4,6 ms par image
  en moyenne sur l'ancien rendu, avant le flou ; (6) l'adoucissement des mouvements scriptés
  (180 ms au départ et à l'arrivée) est RETIRÉ : mesuré, il ne changeait rien à l'à-coup
  (0,50 px par image², dominé par la grille de 0,25 px), le ressort des mouvements lisse déjà ;
  le test protège désormais ce ressort (un bond interrompu au sommet retombe sans chute). Coût si
  faux pour chacune : un réglage, aucun format figé.
  **Épreuve par mutations** (hors dépôt, `run_mutations2.py` du bloc-notes de session) : chaque
  comportement nouveau écrit avant son test y est cassé une fois ; elle a révélé et fait corriger
  quatre faiblesses : un test de mouvement qui ne voyait pas la différence (d'où la décision 6),
  deux mutations de recherche et de calcul trop faibles, et un changement de douceur seul,
  l'œil immobile, jamais construit par les tests (ajouté). Deux tests de plus en sont nés :
  l'intérieur d'un œil reste blanc quelle que soit la douceur ; les formes des gags ont le bord
  des yeux. Résultat final : **32 mutations, 32 détectées** ; tests PC : 8 fichiers, 1 541
  vérifications, `ALL PASSED`.
- 2026-12-15 — **T4 prouvé sur l'appareil** (version finale, journal série) : 5 minutes et demie
  avec les états qui défilent seuls, **aucune image tardive**, 9,9 ms au plus long (budget
  16,7 ms), 3,9 à 4,2 ms par image en moyenne selon la minute, dont 0,75 à 0,94 ms d'attente de la
  liaison écran (le processeur ne travaille pas pendant ce temps) ; décomposition moyenne :
  mouvement 0,13 ms, préparation des contours 0,87, dessin 1,40, conversion en pixels 0,30.
  Aucune commande perdue, aucune erreur de transfert ; mémoire interne libre 250 811 octets
  constants, PSRAM libre 8 357 116 octets constants, pile de la tâche de rendu : 5 468 octets
  jamais utilisés sur 8 192. Formes des gags générées en 353 ms au démarrage.
  **Reste au propriétaire :** regarder sur la dalle (les états défilent seuls toutes les 9 s ; un
  appui sur BOOT reprend la main) et dans le simulateur reconstruit.
- 2026-12-15 — **Regard du propriétaire sur les yeux :** « très bien pour l'instant, s'il le faut on
  corrigera plus tard ; avance sur la suite » → T4 clos, T5 commencé.
- 2026-12-15 — **T5 fait et prouvé sur l'appareil.** Composant `inputs` : trois reconnaisseurs
  portables (`gesture.c`, `motion.c`, `buttons.c`, testés sur PC) et la tâche `sense` (`port/`,
  cœur 0, priorité 5, pile 4 096 octets, chien de garde) ; côté carte, `touch.c` (CST820/FT3168
  par registres, lus sur interruption puis tant qu'un doigt est posé) et `imu_qmi8658.c`
  (identité, remise à zéro, accéléromètre seul ±4 g à 125 Hz). `display_out` reçoit désormais ce
  qui est senti par parties (doigt, gravité, niveaux sonores : chaque tâche pose la sienne, la
  face attend la première posture), et sait s'éteindre en fondu avant un redémarrage. Dans
  `main` : un geste ou un mouvement devient l'événement des yeux correspondant ; BOOT pilote
  toujours la démonstration (le premier appui la ramène au repos) ; PWR court = acquiescement,
  PWR long (2 s) = au revoir, fondu au noir, redémarrage propre.
  **Rouge vu** (fonctions vides : 28, 15 et 15 échecs), puis vert. **Tests PC** : 11 fichiers,
  1 641 vérifications, `ALL PASSED`. **Épreuve par mutations** (`run_mutations_inputs.py` du
  bloc-notes de session) : **38 mutations, 38 détectées**, après dix tests ajoutés pour elle
  (dont celui qui a révélé le défaut de la décision 4) et une troisième tape avancée dans le test
  de la double tape.
  **Décisions :** (1) le tactile est lu par ses registres (5 octets depuis 0x02, même disposition
  sur les deux révisions) plutôt que par deux pilotes ; (2) l'accéléromètre seul, gyroscope
  éteint : rien ne demande une vitesse de rotation ; (3) la tape est dite dès que le doigt se
  lève, la double tape ensuite : la première réaction n'attend jamais une seconde tape ;
  (4) **défaut trouvé par un test** : un doigt simplement posé, qui tremble de quelques pixels,
  devenait une caresse (la LONGUEUR du tracé additionne le tremblement) ; une caresse se mesure
  désormais à l'étendue de son tracé, sa vitesse à sa longueur ; (5) un demi-tour du doigt ne
  compte pas dans un cercle : simulé, sans ce filtre, 166 variantes réalistes d'un frottement
  brouillon passaient pour un cercle (test ajouté) ; (6) **axes du capteur MESURÉS** : son +x
  vers le haut de l'écran, son +z vers le DOS de la carte, donc son +y vers la droite (premier
  passage : tenu en main pour être regardé, il se croyait face contre la table et les yeux se
  fermaient au bout de 2 s) ; (7) la tolérance d'immobilité passe de 12 à 16 px (un doigt appuyé
  glisse : 20 px mesurés sur un appui de 2,7 s ; c'est la tolérance d'un téléphone à cette
  densité) ; (8) la lecture de l'alimentation à 1 Hz est reportée à la batterie (secteur
  d'abord, décision du propriétaire) ; (9) une ligne de journal par contact (durée, échantillons,
  plus long silence, étendue, trajet ; `INPUTS_LOG_TOUCHES`) pour régler les gestes sur de vrais
  doigts ; une ligne par changement de posture. Coût si faux pour chacune : un réglage.
  **Preuve sur l'appareil** (deux séquences jouées par le propriétaire, journal série) : tapes
  aux bonnes coordonnées (les quatre coins aux quatre coins, œil gauche, œil droit, entre-deux),
  doubles tapes, caresses, secousses, prises en main, face contre table puis retourné, bord droit
  vers le sol, 2 appuis longs sur 2, 2 cercles sur 2, BOOT court et long, PWR court, PWR long
  suivi du redémarrage propre (`RTC_SW_CPU_RST`). Tactile : un échantillon toutes les 10 ms
  pendant un contact, jamais plus de 10 ms de silence, aucun échec ; mouvement : 100 lectures
  par seconde, aucune en retard ni en échec ; pile de la tâche `sense` : 1 920 octets jamais
  utilisés ; affichage inchangé (aucune image tardive). À la fin du premier passage, le port USB a
  disparu : le propriétaire avait débranché le câble (dit par lui) ; ce n'est pas un défaut.
- 2026-12-15 — **Retour du propriétaire après T5 :** « rotation 90 degrés à droite, 90 degrés à
  gauche ou 180 degrés ne fait rien ». Conforme à la spec (§ 6.5 « a tilt is compensated by the
  gaze ») et à la décision (2) de T3 (inclinaison rattrapée par le regard puis oubliée en 2,5 s,
  posture du démarrage prise pour droite) : l'effet est trop discret pour être vu. Choix de
  conception soumis au propriétaire avant T6 (le texte et le point d'écoute de T6 suivraient une
  éventuelle rotation du visage).
- 2026-12-15 — **Décision du propriétaire :** pas de rotation du visage, mais une pesanteur :
  « simuler une gravité […] pour 180, 90 droite et 90 gauche → les yeux se rapprochent du bord
  et les deux yeux se rapprochent (l'écart qui les sépare diminue) ». **Faite** (`eyes.c` :
  `gravity_pull`, `keep_pair_inside` ; `director.c` : regard depuis la place des yeux).
  **Décisions :** (1) la pesanteur ne s'oublie pas, à la différence de l'inclinaison (rattrapée
  par le regard puis oubliée, gardée pour les petites inclinaisons) : la spec § 6.5 s'en trouve
  étendue ; (2) la chute croît comme 1 − cos de l'angle (rien debout, presque rien pour une légère
  inclinaison, toute dès un quart de tour), multipliée par la part de la pesanteur dans le plan
  de l'écran (à plat, rien) ; vers le bas de l'écran, aucune chute : debout, les yeux sont à la
  place que leur donne le visage ; (3) l'œil du bas se pose à 16 px du bord ; sur un côté, celui
  du dessus se rapproche de 32 px, jamais à moins de 12 px de l'autre quelle que soit leur
  largeur — **défaut trouvé par un test :** touchés, les yeux s'élargissent (expression attentive,
  œil du côté du regard plus grand) et l'écart tombait à 3 px ; (4) la paire est gardée dans
  l'écran EN PAIRE (un œil poussé contre un bord emmène l'autre) ; (5) la chute est un ressort
  (2,2 Hz, amortissement 0,5) : elle atterrit avec un petit rebond ; (6) le regard part de la place
  des yeux, les formes des réactions (cœurs, spirales) suivent ; (7) la tête en bas, les yeux
  tombent côte à côte sans se rapprocher (la pesanteur ne les pousse pas l'un vers l'autre) :
  proposé comme réglage au propriétaire. Coût si faux pour chacune : un réglage
  (`EYES_GRAVITY_*`).
  **Tests PC :** 9 tests ajoutés (vus rouges avant le code), 11 fichiers, 1 672 vérifications,
  `ALL PASSED` ; **épreuve par mutations** (`run_mutations_gravity.py` du bloc-notes) : **16
  mutations, 16 détectées**. **Simulateur** : curseur de rotation −180°..+180° (l'écran affiché
  pivote, réduit pour tenir dans son cadre ; un toucher sur l'écran pivoté est ramené dans ses
  coordonnées) ; vu dans un navigateur à 1 280 et 390 px de large : aucun débordement, aucune
  erreur, un clic sur l'œil en bas à gauche de l'écran retourné fait cligner l'œil droit de
  l'appareil. **Sur l'appareil** : écrit, puis tourné dans tous les sens par le propriétaire
  (bord droit, bord gauche, tête en bas, à plat) : aucune image tardive, 4,1 ms par image en
  moyenne la minute des chutes, 10,0 ms au plus long. **Reste au propriétaire :** son avis sur la
  distance de chute, le rebond et le rapprochement.
- 2026-12-15 — **Retour du propriétaire :** « c'est très bien mais le mouvement doit être plus
  réactif et plus fluide. Globalement c'est ce qui fait toute la qualité des animations : la bonne
  vitesse, la bonne fluidité et une transition naturelle entre les états → organique et
  réaliste » ; et « pas fan des formes d'yeux en amande ou triangle arrondi […] rester dans un
  registre de carrés et rectangles plus ou moins arrondis et plus ou moins déformés » (planche
  d'expressions d'un robot du commerce en exemple : le registre seul en est repris, pas les
  dessins).
- 2026-12-15 — **Formes : le registre des rectangles, fait.** Paupière du haut droite (horizontale
  ou en biais, jamais jusqu'au coin opposé : `EYES_LID_ARCH` 0), paupière du bas qui monte à plat,
  courbe seulement vers le haut ; la joie courbe l'œil entier (`bend`) au lieu de le creuser ;
  colère et tristesse en trapèzes, soupçon et concentration en fentes droites, yeux fermés en
  traits droits (`EYES_BLINK_BEND` 0), peur en petits carrés arrondis. Un test lit la table
  (`every_face_is_a_rectangle_cut_straight` : aucune courbe en creux, au coin bas d'une paupière
  en biais au moins 30 % de l'œil et la moitié de l'autre coin) ; deux tests qui gardaient
  l'ancien choix (arc, trait qui pend) changent avec la décision. Les 13 états restent distincts.
- 2026-12-15 — **Chute : vraie chute, faite.** Chaque œil tombe avec une accélération
  (`EYES_GRAVITY_FALL_PX_S2` 5 000 px/s²), rebondit en gardant 30 % de sa vitesse
  (`EYES_GRAVITY_BOUNCE`), ne dépasse jamais sa place ; il remonte à sa place sur un ressort plus
  vif (3,5 Hz). Mesuré : l'œil du dessous arrive en 0,12 s, celui du dessus deux images après. Les
  yeux reçoivent la posture rapide (lissée sur 40 ms, à chaque lecture, 100 par seconde : rappel
  `posture` de `sense`), la gravité lente (250 ms) ne sert plus qu'au journal des positions.
  **Faille de test trouvée par les mutations :** « de plus en plus vite » ne distingue pas une
  chute d'un ressort parti du repos (courbe en S aussi) ; ce qui les distingue est de ne jamais
  passer sa place (vérifié). **Mutations : 24 sur 24 détectées.**
- 2026-12-15 — **Images en retard pendant les réactions à formes : défaut d'origine (T3-T4),
  corrigé.** Vu au journal de l'essai : 94 images en retard (35 ms au pire) la minute d'une
  secousse ; relu, le premier passage de T5 avait déjà 95 et 42 images en retard aux minutes du
  vertige et des cœurs (la dernière ligne de statistiques, seule lue alors, n'en avait pas).
  **Mesuré sur l'appareil :** dessiner une spirale coûtait 5,4 ms (370 ns par pixel), deux
  spirales le budget entier. Trois corrections, chacune mesurée : (1) le dessin en nombres
  entiers (16.16, parts sur 12 bits), sans `floorf` ; (2) la zone d'une forme réduite au disque
  où son masque est éclairé (`eyes_sprites_t.reach`, mesuré à la génération : une spirale tournée
  ne déclare plus le carré tourné, deux fois plus grand) ; (3) chaque ligne coupée en bords lus
  avec soin et cœur lu sans vérification (bornes exactes en entiers), les pixels aux quatre points
  noirs sautés. Spirale : 3,1 à 3,6 ms ; **une minute de réactions à formes avec une secousse
  continue simulée : aucune image tardive, 10,9 ms au pire** (budget 16,7). **Hypothèse écartée
  par la mesure :** les masques en mémoire interne ne changeaient rien (même pire image au
  microseconde) ; ils restent en mémoire externe. Tests : la définition d'origine (flottante)
  recopiée dans `test_sprite.c`, le dessin rapide lui est égal à un niveau près (300 formes au
  hasard, en bandes ; et un masque éclairé jusqu'à ses bords) ; **mutations : 5 sur 5
  détectées.** Le code de mesure (provisoire, dans `main/`) a été retiré et le binaire vérifié
  (voir le piège de la date de fichier, mémoire du 15/12).
  **Tests PC :** 11 fichiers, 1 770 vérifications, `ALL PASSED`. Simulateur reconstruit.
  **Reste au propriétaire :** son avis sur la chute plus réactive et les nouvelles formes ; la
  proposition de cligner pendant les grands changements de visage.
- 2026-12-16 — **Réponse du propriétaire : « ok »** (rendu accepté, proposition acceptée).
  **Clignement des grands changements de visage, fait.** Un changement d'expression assez grand
  (sur l'œil qui change le plus : parts de largeur et de hauteur, paupières, biais compté
  double ; `EYES_BLINK_FACE_CHANGE` 0,4) fait cligner les deux yeux à son départ : ils se ferment
  pendant que le visage change et s'ouvrent sur le nouveau. Pas pour des yeux fermés ou
  minuscules, pas pendant une étape qui interdit de cligner, pas à moins de 0,8 s du dernier
  clignement (`EYES_BLINK_FACE_CHANGE_MIN_MS`). Exemples : repos → réflexion, lecture, erreur :
  oui ; repos → attention, attention ↔ écoute : non. **Constat :** les états à scène d'entrée ou
  à boucle (réflexion, connexion…) clignaient déjà par leur scène ; un premier test mesurait mal
  pour cette raison. Les tests comparent maintenant un jumeau dont la règle est désactivée.
  **Mutations : 3 sur 3 détectées** (une faiblesse du test de l'espacement corrigée en route).
  **Tests PC :** 11 fichiers, 1 773 vérifications, `ALL PASSED`. **Sur l'appareil :** la minute qui
  traverse sept changements d'état, aucune image tardive, 10,0 ms au plus long.
- 2026-12-16 — **T6 fait, sauf le regard du propriétaire sur la lisibilité.**
  - **Point d'écoute** (`layer_dot`) : disque de 10 px dessiné en couleur par-dessus les pixels du
    visage (jamais plus sombre : derrière un œil, il disparaît), respiration lente entre 18 et 40 %
    de sa couleur, neuf places en spirale à 4 px de distance, une nouvelle chaque minute, chacune
    autant que les autres. **Correction en route :** la marge de 30 px annoncée « dans un coin
    arrondi jusqu'à 100 px » était fausse (calcul : il en faut 37) ; constante
    `DISPLAY_SAFE_CORNER_RADIUS_PX` 100 et marge 38, prouvées pixel par pixel par le test.
  - **Textes** (`components/texts`, `resources/texts.json`) : un seul fichier source pour les six
    langues ; `tools/glyphs/bake.ps1` en tire les tables C et les glyphes (deux tailles : 26 px
    pour les notices, 20 px pour la carte). **Décision (Ruling) :** les glyphes des six langues sont
    cuits ensemble, pas seulement ceux de la langue configurée — 58 Ko de flash, la langue se
    change sans recuire ; coût si c'est faux : de la flash, abondante. **Décision :** polices
    Inter (la police d'interface de LIA) et Noto Sans CJK SC, licence OFL, prises dans les paquets
    signés d'Alpine 3.22 de l'image des outils (`lia-companion-host:2` : Python, Pillow, polices).
    Un test refuse des textes cuits depuis une ancienne version du fichier (empreinte FNV-1a).
    **Décision :** `APP_LANGUAGE` (« fr ») dans `constants.h` jusqu'à `user_config.h` (T7).
  - **Notices** (`layer_notice`) : une ligne sous les yeux (ligne de base à 56 px du bas), centrée
    sur son encre, fondu d'entrée 250 ms, 2 s, fondu de sortie 400 ms ; la même ligne redemandée
    reste plus longtemps sans saut ; une ligne trop longue est coupée avec « … » (`text_fit`,
    commun avec la carte). Dessinée dans la couverture comme les yeux : blanche, bords doux.
  - **Carte d'état** (`layer_card`, PWR court) : libellés atténués alignés à droite, valeurs
    franches, ensemble centré, 5 s. Elle passe par le noir : la luminosité descend vite (7 % par
    image), l'écran entier est redessiné avec la carte à la place du visage, la luminosité remonte ;
    même chemin au retour. Alimentation lue sur l'AXP2101 (`board_power_read`) : **mesuré**
    `vbus=1 battery=0` (registres 0x20 0x15) sur secteur. Batterie : jauge lue mais non vérifiée
    (pas de batterie montée).
  - **Luminosité** (`brightness`, fonction pure testée) : 70 % à l'écoute, 50 % au repos, 12 %
    endormi, plafond 80 % (constante jusqu'à T7), 1 % par image, 7 % pour la carte ; chaque
    changement de cible est journalisé (« brightness to 50 % (at rest) »). **Mesuré sur
    l'appareil :** repos 50 %, écoute 70 %, carte par le noir, retour au repos.
  - **Constats sur l'appareil, corrigés :** le pilote de l'écran écrivait une ligne à chaque pas de
    luminosité (≈ 70 lignes par fondu) → ses messages d'information sont tus ; les 4 images « en
    retard » d'une minute de cartes étaient les 4 redessins complets faits panneau éteint → comptées
    à part (`late=… (unseen …)`), « en retard » reste la gêne visible.
  - **Demande du propriétaire (16/12, 01 h 07) :** « BOOT → arrêter de parcourir les états et
    scènes, juste écoute activée/désactivée ». Fait : BOOT (court ou long) bascule l'écoute (point,
    notice, réaction « compris » des yeux, visage attentif ou au repos) ; `main/showcase.{c,h}`
    retirés (plus tôt que prévu en T11 ; copie dans le bloc-notes de session). La coupure
    automatique après 5 min sans parole viendra avec la voix (T11).
  - **Simulateur :** il dessine maintenant ce que fait l'appareil (palette, notices, point, carte,
    luminosité simulée) ; une garde de construction (`check_wasm.py`) refuse un moteur qui
    importerait quoi que ce soit de la page (défaut rencontré : `snprintf`), prouvée sur un module
    fautif.
  - **Tests PC :** 16 fichiers, 2 441 vérifications, `ALL PASSED`. **Mutations :** point 12/12,
    texte et notices 18/18, carte, coupe de ligne et luminosité 17/17 (le harnais compte désormais
    un programme de test qui plante comme une détection, et `RUN` vide la sortie après chaque
    test). **Appareil :** 0 avertissement, une minute sans image en retard.
- 2026-12-16 — **Réponse du propriétaire (01 h 26) :** « tout est parfait, continue » → T6 clos.
- 2026-12-16 — **T7, code fait ; preuve sur l'appareil en attente des réglages du propriétaire.**
  - **Réglages** : `config/user_config.example.h` (gabarit versionné, sans secret) et
    `config/user_settings.h`, seul en-tête lu par le firmware : `user_config.h` s'il existe, puis
    le gabarit pour tout ce qui y manque (chaque valeur du gabarit sous `#ifndef`). **Décision :**
    une copie faite d'un ancien gabarit continue de compiler ; sans `user_config.h`, le firmware se
    construit quand même (sans réseau, message CMake). Contrôles à la compilation (bornes,
    longueur des noms et mots de passe Wi-Fi). `APP_LANGUAGE` et le plafond de luminosité quittent
    `constants.h` pour les réglages (`COMPANION_LANGUAGE`, `COMPANION_BRIGHTNESS_CEILING_PERCENT`).
    **Décision :** heures de nuit 23:00-07:00 par défaut dans le gabarit (« » ou deux fois la même
    heure pour aucune) ; `LIA_API_BASE_URL` vide par défaut (l'appareil n'appelle jamais LIA).
  - **Composant `net`** : règles portables testées sur PC — choix du réseau et attentes
    (`wifi_policy`, doublement de 2 s à 5 min, retour au préféré au repos seulement et s'il est
    assez fort, −75 dBm), adresses de LIA (`url_policy` : TLS toujours, HTTP en clair seulement si
    permis et vers une adresse privée ou un nom local, jamais d'identifiants dans l'adresse),
    heures du jour (`daytime` : « HH:MM », fenêtre qui passe minuit, date UTC → secondes depuis
    1970 sans dépendre du fuseau). Côté ESP-IDF : tâche Wi-Fi surveillée par le chien de garde
    (attentes découpées en tranches d'une seconde), heure de la carte au démarrage puis serveur de
    temps (`pool.ntp.org`), réécrite dans l'horloge de la carte ; client HTTP à connexion
    maintenue, magasin de certificats ou autorité privée, réponse plus longue que son tampon
    refusée et connexion fermée, valeur aberrante de la lecture bornée.
  - **Horloge de la carte** : pilote PCF85063 (`rtc_pcf85063.c`), date en UTC, drapeau
    « oscillateur arrêté » lu. **Mesuré :** au démarrage, « no time » (jamais réglée).
  - **Journal :** les réseaux sont nommés par leur rang (1 à 3), jamais par leur nom ; les
    messages d'information du pilote Wi-Fi (nom du réseau, adresse du point d'accès) sont tus.
  - **Décision (Ruling) :** la spécification fait de la tâche `sense` la seule propriétaire du
    bus I2C en marche ; deux accès rares passent ailleurs, par le verrou de bus du pilote : la
    lecture de l'alimentation (carte d'état) et l'écriture de l'horloge après le serveur de temps.
    Coût si c'est faux : un tour de `sense` retardé de moins d'une milliseconde, rarement.
  - **Limite connue :** un réseau masqué (qui ne diffuse pas son nom) n'est pas vu par le balayage,
    donc jamais rejoint (à documenter, T13).
  - **Carte d'état** : Wi-Fi = nom du réseau rejoint, « recherche… » ou « non configuré » ; LIA =
    résultat du contrôle (deux `GET /config` sur une même connexion, sa propre tâche) :
    « joignable », « injoignable », « adresse refusée » ou « non configuré ».
  - **Tests PC :** 19 fichiers, tout vert. **Mutations :** règles réseau 18/18, conversion de date
    2/2. **Appareil (sans réglages) :** démarrage propre, 0 avertissement, 236 Ko de mémoire
    interne libre après démarrage (279 Ko avant le réseau).
- 2026-12-16 — **T7 prouvé sur l'appareil**, réglages du propriétaire pour la PROD (« config
  renseignée pour PROD » ; `LIA_PRIVATE_CA_PEM` laissé vide : la prod passe par Cloudflare,
  autorité publique, et le magasin de certificats l'a validée).
  - **Défaut trouvé et corrigé :** les réglages ajoutés après une première compilation n'étaient
    pas pris (rien ne dépendait d'un fichier absent) ; prouvé par le journal (« the template's »).
    Le dossier `config/` est maintenant surveillé par CMake et la présence du fichier est une
    définition de compilation (`USER_CONFIG_FILE_PRESENT`), qu'un `#error` confronte à ce que voit
    le compilateur.
  - **Mesuré :** réseau 1 rejoint en 6 à 9,4 s (−64 à −70 dBm) ; heure du serveur, réécrite dans
    l'horloge de la carte et relue au démarrage suivant (« from the board's clock ») ;
    `GET /config` en prod : 2 398 puis 1 060-1 078 ms sur une connexion neuve (poignée de main
    TLS), **44 à 57 ms** sur la même connexion ; nuit (1 h 57) : yeux endormis à 12 % une minute
    après le démarrage. Journal brut : aucun nom de réseau, aucune adresse matérielle ni IP.
  - **Mémoire :** le Wi-Fi prend ~90 Ko de mémoire interne (228 → 138 Ko). Une poignée de main TLS
    en mémoire interne faisait tomber le plus grand bloc libre de 94 à 55 Ko ; tampons TLS en
    PSRAM (`CONFIG_MBEDTLS_EXTERNAL_MEM_ALLOC`, `sdkconfig.defaults`) : 82 Ko après le contrôle.
    **Décision :** `CONFIG_MBEDTLS_HAVE_TIME_DATE` reste désactivé (dates des certificats non
    vérifiées, la chaîne l'est) : une horloge inconnue ne coupe pas LIA ; coût si c'est faux : un
    certificat expiré accepté. À revoir avec la voix (T9) : Wi-Fi et lwIP en PSRAM si la mémoire
    interne manque.
  - **Demande du propriétaire (01 h 58) : « l'écran state devra permettre de régler le volume avec
    une barre tactile ».** Fait : sous les lignes de la carte, « Volume » (atténué) et sa valeur
    (« 60 % », écrite par langue : `volume_value`, « {} % » ou « {}% »), puis une piste et son
    bouton ; un doigt posé ou glissé règle le volume par pas de 5, la barre suit le doigt même
    s'il s'en écarte une fois prise, la carte reste tant qu'un doigt la tient, et ces touchers ne
    vont pas aux yeux. Le volume est gardé dans la mémoire de l'appareil (`components/sys`,
    `store` sur NVS, écrit au lever du doigt seulement s'il a changé) et relu au démarrage ; il
    s'appliquera au haut-parleur avec la voix (T10). Tests PC : 386 vérifications de la carte ;
    mutations 8/8 (une faiblesse du test du glissé corrigée en route). Vu dans le simulateur :
    60 % → 95 % par un glissé.
  - **Tests PC :** 19 fichiers, tout vert. **Appareil :** 0 avertissement, démarrage avec
    « volume 60 % (memory: ESP_OK) ».
- 2026-12-16 (nuit) — **Côté LIA, le lot « Accès externe (Audio Direct) » est fait (L1-L8) et prouvé**
  (journal détaillé : `2026-12-15-external-access-audio-direct-plan.md`, décision ADR-424). Ce que le
  micrologiciel utilisera en T8 : `POST {base}/api/v1/assistant/live/sessions` avec
  `Authorization: Bearer <LIA_DEVICE_KEY>` et `{"provider": "fishaudio"}` (le fournisseur que le
  compagnon parle) ; la réponse donne `session_id`, `connection` (`token`), `audio_transport`
  (`webrtc` pour Fish Audio), `credential` (jeton de salle, à rejoindre sous
  `connect_within_seconds`), `setup`, les durées RELATIVES (`expires_in_seconds`,
  `extension_minutes`, `extension_prompt_seconds`) et `lookup_failed_line` (la phrase à rendre à la
  voix si la porte des outils est hors d'atteinte) ; puis `/tools` (`name`, `arguments` →
  `text`, `ok`), `/turns` (204), `/extend`, `/end` (`outcome` → `relay`, `duration_seconds`). Tout
  refus : une phrase en texte brut, son code dans `X-LIA-Error`, `X-LIA-Status: error` ; une
  réussite porte `X-LIA-Status: ok`. **Pour obtenir la clé :** la porte est éteinte par défaut ;
  au prochain déploiement, `EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED=true` dans `.env.prod` (avec
  `LIVE_ENABLED` et `EXTERNAL_ACCESS_ENABLED`, déjà vrais), puis Réglages › Accès externe (Audio
  Direct) › « Créer la clé » ; la clé va dans `LIA_DEVICE_KEY` de `config/user_config.h`.
- 2026-12-16 (14 h 32) — **Le propriétaire a réglé le compagnon sur l'instance Docker de dev** (« j'ai
  mis à jour la config pour tester sur docker dev, dis moi quand tu auras mis à jour le device »).
  Compilé (23 s, aucun avertissement ; `net`, `http`, `app_main` recompilés après ses réglages de
  14 h 31, fichier jamais ouvert), flashé sur COM8 (empreintes vérifiées), un démarrage capturé :
  réglages « the person's », réseau 2 rejoint en 6,4 s (−67 dBm), `GET /config` vers LIA de dev :
  `esp-tls select() timeout` deux fois (connexion TCP jamais acceptée, 10 s) — « c'est normal »
  selon lui. Côté PC : API publiée sur `0.0.0.0:8000`, pare-feu ouvert à Docker en profil Privé et
  Public ; le PC était alors sur la box (Ethernet) ET sur le partage de l'iPhone. **Sa question
  (14 h 42)** : pourquoi le réseau 2 alors que le 1 est l'iPhone ? Règle (`wifi_policy.c`) : au
  démarrage, le premier réseau configuré VU au balayage ; ensuite, toutes les 5 min et au repos
  seulement, retour vers un préféré visible à −75 dBm ou mieux. L'iPhone n'était pas vu : un
  iPhone récent partage en 5 GHz tant que « Maximiser la compatibilité » est coupé (l'ESP32-S3 ne voit
  que le 2,4 GHz), et iOS ne diffuse le partage que l'écran « Partage de connexion » ouvert ou un
  appareil déjà connecté. Réglé de son côté (« ok c'est bon »). **Pour T8 sur l'instance de dev :**
  le certificat de dev (`infrastructure/ssl/generate-certs.sh`) vaut pour `SSL_DOMAIN`,
  `localhost`, `api`, `web`, `127.0.0.1` et l'adresse d'un nom nip.io : le compagnon doit appeler
  ce nom, le certificat auto-signé dans `LIA_PRIVATE_CA_PEM` (`/certs/cert.pem` du conteneur).
- 2026-12-16 (16 h 30) — **T8 commencé** (le lot LIA est clos ; « reprends et continue »).
  **Décision (Ruling) : un lecteur et un écrivain JSON à nous, sans allocation**, plutôt que cJSON
  (présent dans ESP-IDF 5.5, absent de l'image des tests PC, une allocation par nœud) : les
  réponses de la porte sont petites et connues ; coût si c'est faux : du code à tenir, couvert
  par ses tests. Faits, portables, dans `components/lia_client/` : `json_read` (document validé
  d'un bloc, profondeur ≤ 16, membres par nom, chaîne décodée en UTF-8 et refusée entière si
  elle ne tient pas, U+0000 et demi-paires refusés, entiers bornés) — `test_json_read.c` 106
  vérifications ; `json_write` (échappement, UTF-8 rendu valide par U+FFFD, coupe à N caractères
  entiers, corps refusé entier s'il ne tient pas) — `test_json_write.c` 62. Constantes de la
  porte dans `constants.h` (bornes de la porte : nom d'outil 120, tour 4 000 caractères par rôle,
  `detail` 200, identifiant de conversation 128 `[A-Za-z0-9_-]` ; attente de l'outil : clé
  `setup.client_tool_timeout_seconds`, 15 s sinon ; marge 1,5 s). À suivre : `door` (corps et
  lectures des cinq réponses, sur des réponses enregistrées validées par les schémas du serveur),
  file des tours, extension de `net_http` (POST, en-têtes), puis la preuve sur l'appareil.
- 2026-12-16 (17 h) — **T8 : les mots de la porte faits** (`lia_client/door.{h,c}`, portable).
  **Réponses enregistrées produites par les modèles du SERVEUR** : `tools/door_fixtures.py`
  (environnement de l'API LIA) écrit `tests/host/fixtures/door_*.json` (9 réponses : ouverture
  Fish Audio et sans attente, trois résultats d'outil, deux prolongations, deux clôtures), sérialisées
  comme Starlette les envoie ; un changement des réponses de la porte change ces fichiers.
  `run.sh` passe leur dossier (`HOST_FIXTURES_DIR`). Lectures : chaque champ requis, de son type,
  borné (« trop long » distinct de « mal formé », `json_read_string_length` ajouté au lecteur),
  identifiant de session sûr dans un chemin (`[A-Za-z0-9_-]{1,64}`), attente de l'agent lue dans
  `setup` (1-600 s, sinon 15). Corps : discussion nommée → `create: true` (**Ruling** : la personne
  l'a nommée pour l'appareil, elle est créée au premier usage ; coût si faux : une annexe créée par
  une faute de frappe dans `user_config.h`) ; arguments d'outil : un objet JSON tel quel, vide →
  `{}`, autre chose → rien n'est envoyé ; tour : chaque texte coupé aux caractères que LIA garde,
  rien d'entendu → pas de tour ; clôture : mot d'issue de LIA, détail coupé à 200, identifiant du
  fournisseur omis s'il ne correspondrait pas au motif de la porte. Échéance d'une recherche :
  attente de l'agent − 1,5 s, la moitié si elle est trop courte. Tests PC : `test_door.c` 173,
  `test_json_read.c` 112, `test_json_write.c` 62 ; **mutations 25/25 tuées** (3 sources).
- 2026-12-16 (17 h 15) — **T8 : file, client HTTP, tâche de la porte, sonde — faits ; preuve sur
  l'appareil À L'ACCORD du propriétaire.** `door_queue` (portable, sans allocation) : recherches
  d'abord (4 au plus, dans l'ordre), tours dans l'ordre dits (16 au plus, au-delà écartés et
  comptés, textes coupés à un caractère entier), prolongation, clôture en dernier (elle attend
  tout tour dit avant ou après elle ; une seconde clôture garde la première) — `test_door_queue.c`
  114 (rouge vu avant le code), **mutations 8/8**. `net_http_request` (`net/port/http.c`) : GET ou
  POST JSON, clé en `Authorization: Bearer` (jamais journalisée, tampon effacé après usage),
  échéance par requête, `X-LIA-Error` / `X-LIA-Status` / `Retry-After` captés par le
  gestionnaire d'événements ; `net_http_get` passe par elle (comportement inchangé).
  `lia_client` (`port/lia_client.c`, ~370 Ko en PSRAM pris une fois) : une tâche (pile 8 Ko,
  priorité 3, cœur 0) envoie ce qui attend dans l'ordre de la file ; une recherche que LIA ne
  sert pas avant l'échéance reçoit la phrase de la session ; un tour ou une clôture sans réponse
  est retenté 3 fois (2 s, 4 s), un refus ne l'est pas ; le jeton du fournisseur est effacé
  après sa remise. Statuts `LIA_CALL_*` (une collision avec l'énumération locale de `app_main.c`
  l'a imposé). **Sonde** `APP_LIA_DOOR_PROBE` (0 par défaut) : après un contrôle réussi, ouvre
  puis clôt une session sans que personne la rejoigne. Compilé sans avertissement, sonde coupée
  ET allumée (constante remise à 0) ; tests PC : 23 fichiers, tout vert. **Reste** : la preuve sur
  l'appareil contre l'instance de dev (une vraie session Fish Audio sur la clé du propriétaire,
  non rejointe donc non facturée, LIA pouvant mettre son agent à jour) — à son accord, l'appareil
  joignant LIA de dev (nom du certificat de dev, `LIA_PRIVATE_CA_PEM`).
- 2026-12-16 (17 h 20) — **T8 PROUVÉ SUR L'APPAREIL, contre la PROD** (choix du propriétaire :
  « je vais déployer lia en prod, je vais activer la clé audio, je la paramètre puis tu mets à
  jour le device », puis « fichier de configuration à jour […] clé générée en prod »). Version
  d'essai (`APP_LIA_DOOR_PROBE` à 1 le temps de la compilation, remis à 0 dans les sources),
  flashée, un démarrage capturé : réseau 1 en 5,9 s (−61 dBm), heure du serveur de temps,
  `GET /config` 200 (1 072 ms neuf, 210 ms sur la même connexion), `lia_client` 366 776 octets en
  PSRAM, **ouverture 201 en 6 380 ms** (Fish Audio, jeton sur WebRTC, 59 s pour rejoindre, 1 854 s
  avant le plafond, recherches à 23 500 ms), **clôture 200 en 476 ms**, relais `empty`, 5 s
  éveillée ; aucun avertissement. Version normale reflashée et contrôlée (contrôle de LIA 200,
  aucune trace de la sonde). **Mesuré pour la suite :** l'ouverture prend ~6,4 s côté LIA (session
  Fish Audio créée, agent mis à jour) : à montrer par les yeux (`EYES_CONNECTING`) en T12.
- 2026-12-16 (17 h 45) — **Revue adversariale à froid de T8** (consigne du propriétaire, rappelée à
  17 h 27). Quatre défauts, chacun corrigé avec un test vu rouge : (1) **course qui doublait un
  tour** — `door_queue_done` ne retirait un travail que s'il était encore « le suivant » : une
  recherche arrivée pendant l'envoi d'un tour le laissait en tête, renvoyé ensuite (même chose
  pour une prolongation) ; le retrait vise désormais la tête de SA file ; (2) **un tour pouvait
  être perdu** : corps borné à 36 Ko alors que l'échappement peut sextupler deux textes de 8 Ko —
  `LIA_REQUEST_MAX` = le pire cas (≈ 98 Ko en PSRAM, test du plus grand tour) ; (3) l'écrivain
  additionnait avant de comparer (débordement possible) : il compare des restes ; un mutant
  survivant a révélé un cas limite non testé (écriture qui remplit exactement le tampon, terminateur
  hors limite) — test à octet témoin ajouté ; (4) une réussite non signée `X-LIA-Status: ok` (un
  portail captif) passait pour la porte : lue « illisible » ; un tour écarté (file pleine) est
  journalisé avec son compte ; règles d'emploi écrites (rappels courts, clôture refusée pendant
  l'ouverture). Lignes ramenées sous 100 colonnes (dont une de T7). Preuves : 23 fichiers de
  tests PC verts ; **mutations 37/37** (25 + 8 + 4) ; compilation sans avertissement.
- 2026-12-16 (vers 18 h 15) — **T9 commencé : ce qui est gratuit, avant toute salle rejointe** (une
  salle Fish Audio REJOINTE est facturée à la minute sur la clé du propriétaire : son accord sera
  demandé avant la première). **SDK** `livekit/livekit` 0.3.12 récupéré (31 dépendances, dont de
  la vidéo inutile ici) via un composant TEMPORAIRE `components/livekit_trial/` (la dépendance
  passera à `voice_link` en T10). Interface lue : salle créée avec capture publiée
  (`esp_capture`) et rendu souscrit (`av_render`), connexion/fermeture asynchrones, paquets de
  données à sujet, flux de texte par sujet (en-tête, morceaux, fin ; **aucun attribut**).
  **Protocole de l'agent lu à la source** (`@fishaudio/agent-client` 1.0.0 et
  `agent-protocol` 1.1.0, ce que le navigateur de LIA fait tourner) : sujets `agent-event` /
  `client-event` ; de l'agent `client_tool.call {callId, toolName, params, expectsResponse}`,
  `session.ended {reason}`, `error {code, stage, recovered}` ; du client `client_tool.result
  {callId, result | isError}` (≤ 60 000 octets), `user.activity` toutes les 2 s,
  `client.audio_ready {at}` (l'agent attend que le client soit prêt ; l'attribut
  `fish.client.audio_ready` est doublé de ce message, qui SUFFIT), `user.interrupt`,
  `user.hangup` ; transcriptions `lk.transcription` (segment et « final » en attributs :
  invisibles sur l'ESP32 — c'est la mesure 2). **Réglages** : ceux que les exemples du SDK
  déclarent requis sont déjà là (1 000 Hz, optimisation vitesse, PSRAM octale 80 MHz, TLS en
  PSRAM) ; ajoutés : DTLS-SRTP, deux options du client WebSocket, pile de la tâche des
  temporisateurs, 2 serveurs de temps. **Mesuré et écarté** : `SPIRAM_TRY_ALLOCATE_WIFI_LWIP`
  (les exemples l'imposent) laisse MOINS de mémoire interne (100 Ko libres, bloc 59 Ko, contre
  137 et 94 Ko sans lui : ESP-IDF bascule alors le Wi-Fi sur 32 tampons statiques) ; et
  `IDF_EXPERIMENTAL_FEATURES`, dont rien de la chaîne ne dépend. Appareil : yeux intacts (aucune
  image en retard, pire 7,8 ms), Wi-Fi et LIA normaux. Capture avec annulation d'écho : source
  `esp_capture` AEC, disposition `"MR"` (micro puis référence du haut-parleur, que l'ES8311 rend
  sur la voie droite), 2 voies ; option `data_on_vad` (son envoyé pendant la parole seulement).
- 2026-12-16 (vers 18 h 30) — **T9, mesures gratuites faites ; les salles facturées attendent l'accord
  du propriétaire.** Code durable : `board_audio` (ES8311 sur I2S, deux appareils du même codec,
  une tentative par démarrage, échec défait proprement, amplificateur coupé hors ouverture : le
  pilote l'allume en configurant le codec). Code temporaire (`components/livekit_trial`, retiré
  en T10) derrière des interrupteurs à 0 : sonde du codec, banc de connexion. **Mesuré sur
  l'appareil** : bruit de la pièce -61 dBFS (gain micro 24 dB) ; référence du haut-parleur sur
  la voie 2, copie exacte du signal envoyé (avant le volume du codec) : disposition « MR »
  confirmée ; **couplage acoustique fort** : à volume 40/100 le micro entend le haut-parleur 3 dB
  au-dessus du signal joué ; un signal à -6 dBFS donne une crête micro de -7,7 dBFS à 30,
  -1,9 dBFS à 40, **saturée dès 50** (~6 dB par cran de 10). Conséquence pour T10 : au volume par
  défaut (60) l'écho serait écrêté, ce que l'annulation d'écho ne sait pas défaire : borner la
  plage du codec ou baisser le gain micro, à régler à l'oreille avec la vraie voix (mesure 3).
  **Mémoire** : lier le SDK coûte ~27 Ko de mémoire interne statique (plus grand bloc libre au
  repos 69 Ko au lieu de 94) ; la chaîne audio construite (capture avec annulation d'écho, rendu)
  prend 16 Ko internes et 438 Ko de PSRAM ; il reste **75 Ko internes, blocs de 35 Ko au plus,
  avant toute salle** (les piles des tâches audio sont en PSRAM : le SDK les y place). **Trois
  pièges des bibliothèques**, contournés et commentés : `livekit_system_init` doit précéder la
  construction des médias (il installe l'allocateur que le rendu utilise) ;
  `av_render_set_fixed_frame_info` enregistre le format mais répond toujours
  `ESP_ERR_INVALID_STATE` ; un abonnement à un sujet de flux ne lit qu'**un flux à la fois** : un
  second flux de transcription simultané serait jeté sans bruit, d'où un lecteur par flux
  concurrent (4, le maximum du SDK). Et le rendu ferme le haut-parleur à la fin d'un flux, ce qui
  éteindrait le codec partagé avec le micro : la fermeture du haut-parleur n'éteint plus le codec
  (celle du micro le fait).
  Ruling : `board_audio` écrit en T9 et non en T10 — la mesure d'écho en a besoin, et c'est du
  matériel (composant `board`) — coût si faux : nul, T10 l'aurait écrit à l'identique.
- 2026-12-16 (vers 18 h 55) — **T9, une conversation facturée, accordée par le propriétaire (« (a)
  seulement » : 4 min au plus ; les 20 cycles attendront T13).** Premier essai : salle jamais
  jointe — la requête d'ouverture du WebSocket (3 850 octets : le jeton de la salle Fish Audio
  pèse ~3,5 Ko, dans un en-tête) dépassait le tampon de la couche WebSocket d'ESP-IDF
  (`CONFIG_WS_BUFFER_SIZE`, 1 024 ; les exemples du SDK, à jetons courts, ne le changent pas) ;
  session close par la porte (200), rien de joint. Corrigé : tampon de 10 Ko libéré après la
  connexion ; `LIA_CREDENTIAL_MAX` porté de 4 096 à 8 192 (le jeton mesuré prenait déjà 90 % de
  l'ancienne borne). Second essai, **joint ~3 min 47** : connexion en 1,4 s, agent présent en
  ~1 s ; clôture propre (`user.hangup` → `session.ended: user_hangup` → porte 200). Mesuré :
  **mémoire interne tombée à 7,8 Ko au plus bas** pendant la connexion, 26,5 Ko libres (bloc
  13,8 Ko) pendant la session, ~1,5 Mo de PSRAM ; après : 3,6 Ko non rendus (60,9 Ko contre
  64,5), plus grand bloc 21,5 Ko contre 31,7 ; **yeux** : 26 à 117 images en retard par minute
  (0 hors session) et un gel de 730 ms à la connexion (les tâches audio du SDK, priorités 15 à 20
  sur les deux cœurs, prennent le pas sur l'affichage) ; **transcriptions** : la personne arrive
  en flux distincts d'un seul morceau (13-14 octets chacun), l'agent en un flux de 33 morceaux
  (161 octets, 6,4 s) clos « complete » ; **l'agent n'a rien entendu pendant ~190 s**, puis
  quatre courtes phrases et une réponse menée à terme (pas d'auto-interruption sur cette
  réponse, au volume 30) — hypothèse à confirmer avec le propriétaire : micro trop faible à
  distance (gain 24 dB, aucune correction automatique du gain dans la chaîne d'annulation
  d'écho, réglée pour la reconnaissance). Le fournisseur sort des réglages de la personne :
  constante du micrologiciel `LIA_DEVICE_LIVE_PROVIDER` (en Live direct le son ne passe pas par
  LIA : l'appareil doit parler le protocole du fournisseur ; LIA prend le connecteur de ce
  fournisseur du compte). Version normale remise sur l'appareil aussitôt après.
- 2026-12-16 (vers 19 h 20) — **T9, écho creusé** à la demande du propriétaire (« l'avantage du live
  audio est de pouvoir interrompre pendant la prise de parole, dans les deux sens » : l'alternat
  est écarté). Mesures gratuites. (1) **Chaîne de gain** : le pilote ES8311 met le
  préamplificateur analogique au maximum (30 dB, registre 0x14) ; nos « 24 dB » étaient un gain
  numérique ajouté (registre 0x16). Sans gain numérique : +5 dB par cran de 10, propre jusqu'à 50,
  écrêté dès 60 à -21,9 dBFS (facteur de crête 1,20) ; préamplificateur à 15 dB : propre jusqu'à
  80, même plafond à 90. C'est donc **l'entrée analogique du micro** qui sature, à 22 dB sous la
  pleine échelle, et non le haut-parleur ; la marge numérique se récupère après conversion.
  (2) **Annulation d'écho en mode communication** (AEC VoIP économique, réduction de bruit et VAD
  WebRTC ; préamplificateur 15 dB, gain numérique 18 dB) : écho -37 dBFS → sortie -96 dBFS au
  volume 50, -28 dBFS → -89 dBFS au volume 70, aucune parole détectée sur l'écho seul. Coût :
  22 Ko internes, 177 Ko de PSRAM ; une pile de 4 Ko déborde dans `feed()` (16 Ko, en PSRAM).
  (3) **La voix de la personne n'apparaît pas** : rien au-dessus du bruit (-81 dBFS) dans les deux
  fenêtres « parlez », comme l'agent resté sourd ~190 s pendant la conversation. À établir avec
  le propriétaire : a-t-il parlé pendant ces fenêtres ? l'orifice du micro est-il dégagé ?
- 2026-12-16 (vers 19 h 35) — **T9, où est le micro ?** Sonde gratuite, le propriétaire parlant 19 s à
  20-30 cm. Signal au volume 50 : -40,9 dBFS amplificateur allumé, -79,2 dBFS coupé (l'écho passe
  par l'amplificateur). **Aucune entrée n'entend la voix** : MIC1 -76,6 dBFS en parlant contre
  -75,6 en silence ; MIC2, MIC1+MIC2 et micro numérique : rien. Un micro analogique sain avec
  30 dB de préamplification recevrait une voix à 25 cm vers -40 dBFS : il manque 35 à 40 dB.
  Waveshare : micro analogique sur l'ES8311 (donc MIC1, différentiel), carte livrée sous
  boîtier. Hypothèse : orifice obstrué (film, boîtier) ou capteur défaillant ; vérification
  physique demandée au propriétaire. Côté écho, la conversation pleine est tenable (mesures de
  19 h 20) : seule l'écoute de la pièce bloque.
- 2026-12-16 (vers 19 h 55) — **T9, micro et double parole tranchés.** Les deux essais « sourds »
  étaient faussés (un doigt sur l'orifice, puis le propriétaire pas prêt) : refait, la voix seule
  arrive à -59 dBFS au micro (préamplificateur 15 dB, gain numérique 18 dB), reconnue comme
  parole 130 fois sur 140. **Comparaison de quatre réglages du frontal** (écho d'un signal proche
  de la parole au volume 70, puis la personne parlant par-dessus ; sortie du frontal, sans
  contrôle de gain) :

  | Réglage | Écho résiduel | Personne par-dessus | Écart |
  |---|---|---|---|
  | communication, économique, réduction de bruit | -96 dBFS | -72 dBFS | ~24 dB |
  | communication, haute performance, réduction de bruit | -96 dBFS | -75 dBFS | ~21 dB |
  | communication, économique, sans réduction de bruit | -80 dBFS | -70 dBFS | ~10 dB |
  | reconnaissance, haute performance (linéaire) | -83 dBFS | -63 dBFS | ~19 dB |

  Dans tous les cas, **la voix reste 10 à 24 dB au-dessus de l'écho résiduel pendant que
  l'appareil parle** : l'interruption à la voix est faisable. Le détecteur de parole du frontal
  ne la signale pas à ces niveaux bas (-63 à -75 dBFS, sans gain) ; il faudra un gain après
  l'annulation d'écho (contrôle automatique ou gain fixe) avant l'envoi. Choix pour T10 :
  préamplificateur 15 dB, gain numérique 18 dB, frontal « communication, économique, réduction de
  bruit » suivi d'un gain, volume du codec plafonné vers 70 (à régler à l'oreille), source de
  capture propre au compagnon (celle du SDK fige le mode reconnaissance). Une session facturée
  de validation viendra en T10, avec l'accord du propriétaire.
- 2026-12-16 (vers 20 h 15) — **T10 commencé : le protocole et les tours (fonctions pures).** Le
  propriétaire a validé la suite sur ces bases. Le lecteur et l'écrivain JSON sortent du client de
  la porte dans un composant `json_lite` (le lien vocal en a besoin sans dépendre de la porte ;
  le nom `json` masquait le cJSON d'ESP-IDF, dont dépendent le SDK et ESP-SR). `voice_link` :
  `fish_protocol` (jeton de session, refusé hors LiveKit et hors wss:// ; messages de l'agent,
  une fin à la raison inconnue ignorée entière comme le dit le protocole ; résultat d'outil
  remplacé au-delà de 60 000 octets par l'erreur courte du client officiel) et `transcript`
  (tours rebâtis de la forme des flux). Preuves : 25 fichiers de tests PC verts (185 et 46
  vérifications pour les deux nouveaux) ; mutations 12/12 et 13/13. Appris du protocole officiel
  (`@fishaudio/agent-protocol` 1.1.0) : l'agent signale « prêt » par un attribut que le SDK de
  l'ESP32 ne lit pas ; le signal « audio prêt » partira quand l'agent apparaît dans la salle
  (envoyé à la connexion, il a pu se perdre pendant la session facturée du 16/12).
- 2026-12-16 (vers 21 h) — **T10, étapes 1, 2 et 4 écrites ; étape 5 bien avancée** (le
  propriétaire dîne : rien de sonore pendant son absence, le banc vocal attendra). `board_audio`
  : préamplificateur réglable (le pilote le remet à 30 dB à chaque mise en marche, mesuré dans
  `es8311_start`), gains 15 + 18 dB. `voice_capture` : source `esp_capture` propre (AFE
  communication économique + réduction de bruit + gain linéaire et gain automatique, à régler au
  banc ; AFE fait et défait sur une pile interne ; alimentation sur pile PSRAM ; niveau du micro).
  `voice_link` : une tâche possède la salle (rappels du SDK copiés et postés), « audio prêt » à
  l'arrivée de l'agent (réessayé tant que le canal de données refuse), activité toutes les 2 s,
  agent absent 15 s ou salle non jointe 30 s → perdue, raccrochage puis fermeture, tours remis à
  l'application, niveau de la voix de l'agent (rappel du rendu), volume 0-100 % → codec 35-70.
  Tâches du SDK replacées : tout l'audio sur le cœur 0, l'encodeur Opus sur le cœur 1 sous
  l'affichage (assertion à la compilation). Le réseau coupe l'économie d'énergie de la radio
  pendant une conversation (`net_set_idle`). **Mesuré sur l'appareil, sans salle** : le lien se
  construit (`ESP_OK`) ; les yeux : 0 image en retard sur une minute. **Mémoire** : lier la pile
  vocale coûtait 33 Ko de mémoire interne statique (`idf.py size-components` : code d'Opus en
  IRAM 5,8 Ko, tables d'ESP-SR 5,9 Ko, WebRTC 4,1 Ko, tampon circulaire 3,8 Ko…) ; replacé en
  flash ce qui n'a pas à tourner depuis l'IRAM (FreeRTOS hors interruptions, tampon circulaire,
  optimisations de vitesse du Wi-Fi) : **+32 Ko** (statique 210,7 → 178,6 Ko ; libre après
  démarrage 99,8 → 131,5 Ko ; lien construit 82 Ko, bloc 41 Ko → 114 Ko, bloc 74 Ko), sans image
  en retard ni effet sur le réseau. Piège de méthode : `idf.py size` recompile d'abord ; mesurer
  avec l'interrupteur encore levé. Relecture à froid du lien : trois défauts corrigés (un rappel
  laissé vide plantait à la première session : remplacé par un rappel sans effet ; la copie de
  l'accréditation effacée avant d'être rendue ; l'abandon d'« audio prêt » désormais dit).
- 2026-12-16 (vers 22 h) — **T11, étapes 1 à 3 faites (pures, tests d'abord)** : `listening`
  (77 vérifications ; mutations 16/16, dont un survivant tué par un test ajouté : session reprise
  ailleurs puis réseau perdu → rien à clore à la porte), `refusals` (55 ; 4/4 : codes de
  `external_access/errors.py`, `live/errors.py` et des plafonds `usage_limit_exceeded`,
  `instance_budget_exhausted` → avis « budget atteint »), `eye_mapping` (28 ; 7/7 : consultation,
  puis voix de l'agent, puis la personne, puis réflexion bornée à 6 s, niveaux tenus 400 ms).
  Le lanceur des tests PC accepte plusieurs lignes `sources:` (chacune sous 100 colonnes) ; 28
  fichiers de tests PC verts. Reste l'étape 4 (le port : tâche, file, câblage porte, lien,
  bouton, réseau, affichage ; textes d'avis nouveaux et glyphes recuits).
- 2026-12-16 (soir, propriétaire au dîner : rien de sonore ni de facturé) — **T11, étape 4
  faite** : le port `companion_app` (une tâche, pile en PSRAM, qui n'écrit jamais la flash ; une
  file ; un battement de 100 ms) relie le bouton, le réseau, la porte, le lien et l'écran, sous
  l'interrupteur `APP_VOICE_ENABLED` (0 tant que la session de validation n'est pas accordée ;
  à 0, le bouton ne fait que le point, comme avant). Décisions :
  - **Aucune attente sans fin** (trouvé en écrivant le port : une réponse perdue laissait
    l'appareil bloqué, sans personne pour le redémarrer) : ouverture 45 s, salle 60 s, clôture
    60 s, chacune au-delà des bornes propres de la porte et du lien (assertions à la
    compilation ; la première valeur de 45 s pour la salle *égalait* les 30 + 15 s du lien, le
    test l'a refusée). Au repos, ce qui arrive encore d'une session abandonnée est lâché : une
    ouverture tardive est close aussitôt, une salle tardive quittée aussitôt (sinon micro
    ouvert et minutes facturées derrière un point rouge).
  - **Famille d'une consultation** : LIA ne la donne qu'avec la réponse, mais elle dépend de
    l'outil seul (`activity_family` lit son manifeste) ; l'appareil retient, pour la session, la
    famille que LIA a donnée à chaque outil (`lookup_families`, empreintes FNV-1a, ~180 octets) :
    dès le deuxième appel d'un outil, les yeux montrent sa vraie variante ; au premier, la
    variante générique. Jamais une supposition.
  - L'accréditation voyage dans le message qui la possède (copie PSRAM, effacée puis libérée
    après lecture, ou par l'émetteur si la file est pleine) ; la phrase « consultation
    impossible » est lue chez son seul propriétaire (`lia_client_lookup_failed_line`, sous
    verrou) ; un appel impossible revient en suite d'événement, jamais en récursion (sinon
    l'identifiant de conversation était effacé avant la fin à la porte).
  - Les yeux ont un seul écrivain par période : l'application pendant une session, la boucle
    principale au repos (elle reprend en moins d'une seconde).
  - Volume : la bibliothèque du codec ne verrouille rien et le moteur de rendu ouvre le codec
    depuis sa tâche ; un réglage reste stocké et réappliqué à chaque flux ; résidu documenté
    (un cran de retard au pire si le curseur bouge à l'instant exact où un flux s'ouvre).
  - Onze avis en six langues (`resources/texts.json`, glyphes recuits), tous tenant sur leur
    ligne sans points de suspension (test) ; table avis → texte avec assertion à la compilation.
  Preuves : 29 fichiers de tests PC verts ; mutations 20/21, le survivant était une garde morte
  (une clé n'est jamais 0), retirée ; deux constructions sans avertissement ; sur l'appareil, la
  version avec la voix démarre (`voice started: ESP_OK`, interne libre 101,5 Ko, plus grand bloc
  59 Ko, aucune image en retard), sans session ouverte, puis la version livrée remise.
  Note pour T12 : la tâche de l'application a sa pile en PSRAM ; l'identifiant de session écrit
  en flash devra l'être depuis une tâche à pile interne.
- 2026-12-16 (soir) — **Relecture adversariale à froid de T10 et T11** (chaque fichier : lien,
  capture, protocole, transcription, audio de la carte, réseau, client de la porte, écoute, avis,
  yeux, familles, port, `app_main`). **Dix défauts corrigés** :
  1. Le niveau de la voix de l'agent restait figé quand plus aucune image sonore n'était jouée
     (pauses d'un flux, fin de session) : yeux « parlant » sans fin et parole entretenant la
     session ; il vaut silence après 300 ms sans image (`VOICE_LEVEL_FRESH_MS`).
  2. Un départ refusé par une file du lien pleine était pris pour une salle partie : la session
     était close à la porte, salle toujours jointe (micro ouvert, minutes facturées, point
     rouge) ; le départ est désormais un drapeau lu à chaque battement, jamais perdu.
  3. La fin au silence comptait le niveau du micro : une télévision ou une musique gardait la
     session (et ses minutes) ouverte ; elle compte maintenant les **mots transcrits** des deux
     côtés et la voix de l'agent (`on_words`) ; le niveau du micro ne sert plus qu'aux yeux.
  4. « Consultation demandée » partait après la remise à la porte : une réponse instantanée
     pouvait la précéder (compteur bloqué à 1, fin au silence désactivée) ; elle part avant, et
     un appel que la porte refuse est retiré sans rien apprendre (`lookup_families_withdraw`).
  5. Une réponse perdue retenait une session muette pour toujours : une consultation la retient
     au plus `LIA_TOOL_WAIT_MAX_S` + 60 s (`LISTEN_LOOKUP_MAX_MS`, assertion).
  6. Un démarrage de la voix raté laissait BOOT muet : avis « Voix indisponible » (6 langues).
  7. La copie de l'accréditation libérée sans être effacée quand le lien refusait la jonction.
  8. L'échec du réglage du préampli du micro, tu : il est dit.
  9. Le refus d'un appel trop long nommait « les arguments » même quand c'est le nom.
  10. Le premier envoi du sous-projet aurait été bloqué par le balayage de secrets du pre-push :
      jetons d'essai en forme de JWT (factices, mais la règle `jwt` de gitleaks les refuse) et un
      identifiant de session à forte entropie (`generic-api-key`) ; remplacés par des valeurs
      opaques (le générateur `tools/door_fixtures.py` aussi, fixtures régénérées). Balayage réel
      du sous-projet avec le gitleaks épinglé du dépôt et sa configuration : ne restent que des
      fichiers ignorés par git (la clé de `config/user_config.h`, jamais lue ; deux certificats
      d'exemple d'une bibliothèque téléchargée).
  Preuves : 29 fichiers de tests PC verts ; mutations des ajouts 4/5 (le survivant, retour
  anticipé du retrait, ne diffère que si l'agent réutilisait un identifiant d'appel :
  équivalent) ; deux constructions sans avertissement ; sur l'appareil, la version avec la voix
  démarre (interne libre 101,4 Ko, bloc 59 Ko, aucune image en retard), sans session, puis la
  version livrée remise. **Mineurs différés** : `timeoutMs` de l'agent lu mais non utilisé (LIA
  garantit attente de l'agent = attente annoncée, une seule source :
  `fishaudio_live.tool_timeout_seconds`) ; les yeux restent en consultation tant qu'une réponse
  perdue est attendue (bornée par la fin de session) ; « Déjà en conversation » si l'on rappuie
  pendant que la porte clôt encore la session précédente après une perte de réseau ; un bruit
  fort montre les yeux « à l'écoute » (visuel seulement). **Point ouvert (propriétaire)** : la
  ligne « Session » de la carte d'état (« dernière session », spécification § 6.7) reste « pas
  encore » : mesuré, 37 des 84 avis (14 × 6 langues) y seraient tronqués (l'allemand presque
  tous) ; proposition : un vocabulaire court propre à la carte (un ou deux mots par issue).
- 2026-12-16 (vers 22 h 50) — **T12, étapes 1 et 2 faites** (découpage : 1 garde des
  plantages et mode sans échec ; 2 couverture des chiens de garde ; 3 seuils mémoire au repos ;
  4 redémarrage d'entretien nocturne ; 5 session orpheline, l'identifiant gardé par la porte
  elle-même depuis sa tâche à pile interne ; 6 batterie **différée**, décision du propriétaire
  « secteur d'abord, batterie plus tard »).
  - `sys/crash_guard` (pur) : la raison du démarrage lue par le port (`esp_reset_reason`) ;
    alimentation et hôte (écriture, moniteur) remettent le compte à zéro, un redémarrage
    logiciel n'est propre que s'il a été annoncé (`restart_cleanly`, seul redémarrage voulu du
    micrologiciel), panique, chiens de garde et chute de tension comptent ; un démarrage qui a
    vécu 120 s remet le compte à zéro ; trois de suite → mode sans échec (ni réseau ni voix,
    yeux vivants, avis « Mode sans échec » en six langues, aussi au bouton). Mémoire RTC non
    initialisée, jamais crue sans sa marque ; une marque « propre » abîmée ne vaut rien.
  - `sys/busy_watch` (pur) : la porte (un appel : `NET_HTTP_TIMEOUT_MS`, une consultation :
    l'attente que LIA lui donne, + 30 s) et le lien (un tour de sa tâche, 30 s) disent quand un
    travail commence et finit ; la boucle principale, désormais sous le chien de garde
    matériel, redémarre en nommant la tâche dont le travail dépasse son échéance (compté comme
    plantage). La tâche de l'application est sous le chien de garde matériel ; la durée de
    fermeture d'une salle est journalisée (à relever en validation).
  - `store.c` rangé dans `sys/port/` (le code pur de `sys/src/` tourne dans les tests PC).
  - **Tests PC sous détection des comportements indéfinis** (`-fsanitize=undefined` en mode
    piège, sans bibliothèque d'exécution : l'image est musl) : les 31 fichiers passent, aucun
    défaut latent ; un accès hors tableau survivait aux mutations sans elle.
  Preuves : tests PC 31 fichiers verts ; mutations `crash_guard` 9/9 (deux trous trouvés et
  bouchés : un défaut pendant un redémarrage voulu reste un plantage ; une marque abîmée ne
  vaut rien), `busy_watch` 9/9 ; sur l'appareil, sonde de plantage : écriture USB (raison 11,
  compte 0) → trois paniques (raison 4 : 1, 2, 3) → **mode sans échec**, sans réseau, stable ;
  « start survived its first 120 s » ; sonde de tâche coincée : « task stuck_probe stuck
  beyond its deadline » → trois → mode sans échec ; version avec la voix 40 s sans aucun
  déclenchement des chiens de garde ; version livrée remise (sondes à 0).
- 2026-12-16 (23 h-23 h 30, propriétaire présent) — **Banc voix (T10, étape 3) puis première
  session de validation facturée.** Banc (gratuit, personne prête au second essai) : silence
  -96 dBFS, voix à 25 cm **-34 dBFS**, à 1 m -36 dBFS, écho seul au volume maximal du curseur
  -58 dBFS, voix par-dessus -46 dBFS : chaîne saine, gains gardés. Session : un premier essai
  annulé par un second appui pendant les 7,7 s de l'ouverture (rien de joint ; **défaut
  d'ergonomie : aucun retour visible pendant l'ouverture**, à corriger) ; le second : ouverture
  6,3 s, salle jointe, voix de l'agent reçue, une consultation rendue en 273 ms, puis, ~15 s de
  conversation plus tard, **chien de garde** (boucle principale et réseau) et redémarrage ;
  trace décodée : `feeder → afe_feed → aec_process → esp_voip_process_api` : l'annulation
  d'écho tourne dans l'alimentation du micro (priorité 8, cœur 0, avec WebRTC, le décodeur Opus
  et la radio), elle a pris du retard et affamé tout ce qui était sous elle (la file du lien a
  débordé, `queue full: event 7`). Corrigé : alimentation sur le cœur 1, priorité 5 sous
  l'affichage (assertion), et `voice_link/feed_pace` (pur, 115 vérifications) : une
  alimentation qui trouve ses données prêtes 8 fois de suite cède un tick ; le journal compte
  ces cessions. Après le redémarrage, l'ouverture suivante a été refusée (409
  `session_in_progress`) : la session laissée ouverte chez LIA se termine par l'interface web
  (« Terminer cette session », `POST /live/sessions/current/end`) ; la fermeture automatique
  au démarrage est l'étape 5 de T12. Tests PC 32 fichiers verts.
- 2026-12-16 (23 h 30) — **Seconde session de validation** (alimentation sur le cœur 1) : plus de
  plantage sur 2 min 30 ; ouverture 9,5 s, consultation 0,9 s, 5 échanges gardés par LIA,
  mémoire interne au plus bas **42 Ko** (bloc 30 Ko), salle fermée en 390 ms ; yeux : 21 images
  en retard sur la 2ᵉ minute, une à 39 ms (rendu 6-6,7 ms par image en session contre ~3 au
  repos). **Mais** (retour du propriétaire : « il comprend mal ce que je dis et impossible de le
  couper ») : `6118 chunks fed, 543 ticks yielded behind the voice` : l'annulation d'écho (VoIP,
  dans `feed()`) en retard ~71 % du temps, environ un tiers du son du micro perdu : voix hachée
  pour l'agent, d'où compréhension et coupure impossibles. Limite de CALCUL. Vérifié : l'encodeur
  Opus de la capture tourne déjà à la complexité 0 (`ESP_OPUS_ENC_CONFIG_DEFAULT`, gmf_audio) :
  pas un levier. Options présentées au propriétaire (point d'étape) : (a) annuleur d'écho plus
  léger (type SR, mesuré en T9 : 20 dB entre écho et voix par-dessus) et/ou filtre d'écho plus
  court, coût mesuré d'abord sur l'appareil (gratuit) ; (b) yeux à 30 images/s pendant une
  conversation (choix d'apparence : le sien) ; l'alternat reste écarté. Défaut d'ergonomie à
  corriger : aucun retour visible pendant les 6-10 s de l'ouverture.
- 2026-12-16 (23 h 40-minuit) — Le propriétaire retient (a) et demande une recherche :
  Espressif (ESP32-S3) chiffre l'annulation d'écho VoIP à 27-32 % d'un cœur (trames 16 ms, ~60 %
  pour toute la chaîne « communication ») et la SR à 7-14 % (trames 32 ms) ; sa source de
  capture AEC pour les agents vocaux LiveKit (`esp_capture`) prend `AFE_TYPE_SR` en
  `AFE_MODE_LOW_COST` ; le mode « FD » n'existe pas dans notre esp-sr 2.1.5. Frontal passé en
  SR (`VOICE_FRONT_END_VOIP` 0, NS et AGC WebRTC gardés) ; l'alimentation journalise son coût.
  Banc : **44 % du temps de la voix** (temps écoulé, affichage compris), aucun retard ; voix à
  25 cm -41 dBFS, à 1 m -44, écho seul -53, voix par-dessus -42 (écart 11 dB comme en VoIP),
  silence -79. Session 3 : refusée 409 (une session restée ouverte chez LIA). Puis le
  propriétaire, seul : « il plante à chaque fois que je lui parle » ; trace capturée : chien de
  garde sur **IDLE1** (cœur 1 saturé) pendant que `aenc_0` encodait (`silk_Encode`) ; cœur 0
  inoccupé au même instant. Le cœur 1 porte l'affichage (~40 % en conversation), l'encodeur
  Opus et l'annulation d'écho : la parole fait passer la somme au-delà de 100 %. Version
  livrée remise. À faire avant toute nouvelle session : rééquilibrer les cœurs (encodeur sur le
  cœur 0) avec une mesure par tâche et par cœur pendant la session (au lieu d'estimer) ; fermer
  au démarrage la session laissée ouverte par un plantage (T12, étape 5 : sans elle, chaque
  plantage bloque LIA en « session en cours ») ; « Patiente un peu… » (demande du propriétaire)
  pendant l'ouverture et la jonction.
- 2026-12-17 (minuit-1 h 10) — Le propriétaire : « la session ouverte est un bug, je n'ai jamais
  rien dû fermer en prod ». **Journaux de production lus en lecture seule** (son accord ; Loki
  depuis `lia-api-prod`, événements et identifiants tronqués seulement) : la 2ᵉ session (ouverte
  23 h 31 min 46 s) n'a **jamais reçu de fin** (aucun `live_session_ended` ; « remplacée » 1 287 s
  plus tard) : défaut de l'APPAREIL (fin non partie ou jamais arrivée ; la capture s'était arrêtée
  0,3 s trop tôt pour dire laquelle). LIA garde par construction une réservation dont le
  propriétaire n'a rien dit (ADR-378 ; et le code en cours d'une autre session refuse une session
  éveillée au lieu de la remplacer). Faits ensuite, avec son accord :
  1. **Étape 5 de T12 : la session orpheline** : la porte garde l'id en flash à l'ouverture
     (`sys/store` : chaînes ajoutées ; écrit depuis la tâche de la porte, pile interne), l'efface
     sur une fin répondue, le garde si la fin est restée sans réponse ; au démarrage, dès que LIA
     répond, la fin habituelle (`error`, `device_restart`) part avant toute ouverture (une
     ouverture demandée entre-temps la suit). **Prouvé deux fois en réel** : après chaque
     plantage, « a session the last start left open is ended first » → fin 200 → la session
     suivante s'est rouverte sans 409.
  2. **« Patiente un peu… »** (mots du propriétaire) pendant l'ouverture et la jonction, redit
     toutes les 1,5 s (`listening` pur, `NOTICE_WAITING`, `NOTICE_COUNT` borne la table) ;
     **« Initialisation… »** au démarrage jusqu'au Wi-Fi rejoint et LIA joignable (90 s au plus,
     BOOT le redit pendant ce temps) : mesuré 12,7 s.
  3. **Mesure de charge par tâche et par cœur** (`sys/cpu_census`, pur + port ; statistiques
     FreeRTOS activées) chaque minute : au repos, cœur 0 libre 94-97 %, cœur 1 libre 84-94 %.
  4. Encodeur Opus déplacé sur le cœur 0 (assertions : l'encodeur et l'annulation d'écho sur deux
     cœurs ; au cœur de l'affichage, sous lui).
  **Session 4 : deux plantages** (« ça plante quand je l'interromps »), à 13 et 22 s de
  conversation : chien de garde, **main et net affamés sur le cœur 0** pendant que `aenc_0`
  encodait (`silk_Encode`, `silk_find_pred_coefs_FIX`…). Sur le cœur 1 il affamait IDLE1, sur
  le cœur 0 il affame main et net : l'encodage Opus de la voix ne tient pas dans la marge qui
  reste, où qu'il soit. Le SDK ne fixe aucun débit (`enable_capture_sink`) ; complexité 0 par
  défaut. Version sans voix remise pour la nuit. **Prochaine étape (gratuite, sans son) :
  mesurer le coût de l'encodeur seul** (trames de 20 ms d'un signal vocal synthétique, réglages de
  la chaîne) et la charge par tâche PENDANT une conversation (version de diagnostic : chien de
  garde non fatal, recensement sur une tâche haute toutes les 5 s), puis répartir le budget.
- 2026-12-17 (1 h 30-3 h) — **Décision du propriétaire : semi-duplex pour l'instant** (« et si on
  abandonne le full duplex pour l'instant ? », puis « fais le maintenant… je veux une version
  complète et fonctionnelle »). Conçu avant d'être codé, puis fait en quatre lots, chacun relu à
  froid :
  1. **Barrière des tours** (`voice_link/turn_gate`, pur : 61 vérifications, 12 mutants tués) :
     le micro suit le haut-parleur. Fermé dès qu'une trame de la voix de l'agent (≥ −55 dBFS) est
     confiée au codec, avant qu'elle sonne (le DMA la joue jusqu'à 90 ms plus tard), et 400 ms
     après le dernier son (DMA 90 ms + trame 20 + écho ~150 + morceau du micro 32). La voix vient
     par salves. Un toucher pendant que l'agent est entendu coupe sa réponse : toute salve
     commencée moins de 1,5 s après le toucher est cette réponse encore en route, jouée en silence
     (4 s au plus) ; une salve plus tardive est une nouvelle réponse, entendue. **Défaut trouvé en
     revue et corrigé par le modèle** : un micro rouvert dès le toucher aurait envoyé à l'agent ce
     que le DMA tenait encore, avec son écho ; il se rouvre une traîne après le dernier son.
  2. **Haut-parleur à nous** (`voice_speaker`, rendu `av_render` sur le codec) : celui
     d'`av_render` n'observe une trame qu'après l'avoir écrite (`i2s_render.c`), trop tard pour
     fermer le micro comme pour couper.
  3. **Reprendre la parole d'un toucher** : une tape ou un appui tenu pendant une session
     (`companion_app_interrupt` → `voice_link_interrupt`, un drapeau lu à chaque battement, comme
     le départ) ; l'agent reçoit `user.interrupt`.
  4. **Frontal sans annulation d'écho** : SR, entrée « MN », réduction de bruit et gain WebRTC
     gardés, nourri de silence pendant que l'agent sonne.
  5. **Voix de l'agent décodée au débit du haut-parleur** (16 kHz mono, au lieu de 48 kHz stéréo
     converti) : enveloppe `--wrap=av_render_add_audio_stream`, la seule porte du SDK vers le
     décodeur ; vérifié dans le binaire (l'appel du SDK aboutit à l'enveloppe).
  6. `voice_media` (médias, placement des tâches) séparé de `voice_link` (la salle).
  **Banc de charge gratuit et silencieux** (`livekit_trial/load_probe`, `APP_T12_LOAD_PROBE`) :
  les médias d'une session sans salle, codec en sourdine vérifiée avant toute lecture, quatre
  phases de 30 s, recensement par cœur. Mesuré, décodage à 16 kHz, cœurs occupés (0 / 1) : la
  personne parle (deux encodeurs, un majorant) 37 % / 87-90 % ; les deux à la fois 40-42 % /
  81-82 % ; l'agent parle 33-35 % / 32-33 % ; rien en retard (1 500 trames sur 1 500, aucun
  paquet de l'agent en retard). Les yeux : 9-10 % du cœur 1 (les « ~40 % en conversation » d'avant étaient du temps écoulé, pas
  du calcul). Encoder une voix en Opus : 46-50 % d'un cœur (SILK, complexité 0) ; l'alimentation
  du micro (réduction de bruit et gain, dans `feed()`) : 25 % du cœur 0 sur une voix, 4-6 % sur le
  silence de la barrière. Décodage 48 kHz stéréo comparé : décodeur 22 % au lieu de 15-16 %
  (l'agent parle), 26 % au lieu de 19 % (les deux) : gardé à 16 kHz. Placement validé :
  l'encodeur sur le cœur 1 sous l'affichage, l'alimentation et le décodage sur le cœur 0. Une
  réponse coupée pendant que la personne parle : ~60 % du cœur 0 par addition, réseau en sus.
  En route : la pile de 8 Ko du banc a débordé (Opus encode sur la pile de son appelant : 40 Ko,
  comme le SDK) et le garde-fou a refusé de relancer le banc après la panique (cause 4) ; la
  console USB série/JTAG, sans pilote, abandonne des lignes en rafale : la capture passait par la
  redirection de PowerShell, trop lente (`tools/serial_capture.py --out` écrit lui-même le
  fichier) ; restent des pertes ponctuelles de lignes de journal, jamais de mesure.
  Recensement par cœur toutes les 15 s pendant une session (une minute au repos) : des chiffres
  même si une session tombait tôt. **Version livrée : voix activée** (`APP_VOICE_ENABLED` 1 : BOOT
  ouvre une vraie session, facturée) ; démarrage vérifié sur l'appareil, sans session : voix prête,
  ~100 Ko internes libres, cœurs libres à 96,5 % et 93,1 %. Tests PC 34 fichiers verts. Reste :
  la session de validation facturée, au rythme du propriétaire ; puis retrait de `livekit_trial`.
- 2026-12-17 (3 h-5 h 40, propriétaire absent : rien flashé, promesse tenue) — Retour du
  propriétaire après le semi-duplex : « ça fonctionne bien », mais (1) l'appareil redémarre quand on
  repasse en écoute inactive après une discussion, (2) les yeux sont trop statiques. Consigne :
  autonomie sur les yeux, techniques d'animateurs professionnels, « exagérés mais justes », chaque
  animation nettement distincte (« la subtilité n'est pas possible »), yeux plus petits pour gagner
  en dynamisme, respiration, gyroscope « avec précision et accélération », compteur de durée en
  écoute active. Lots, chacun en TDD, revue à froid, contrôle au simulateur, puis mutations :
  - **E, vidage mémoire après plantage** (cause du redémarrage inconnue à la lecture du code) :
    image ELF en flash (partition `coredump` 0x40000, la dernière : NVS intacte), résumé du
    dernier plantage au démarrage (`tell_the_last_crash`), le chien de garde des tâches bloquées
    finit par `esp_system_abort` (détails dans l'image). Prouvé sur l'appareil par un abandon
    volontaire (`coredump-info` désigne la ligne), partition effacée ensuite. **Attendu : que le
    propriétaire reproduise le redémarrage** ; lire alors `idf.ps1 -p COM8 coredump-info`
    (construction 267d0dee, ELF archivé).
  - **F1, proportions et respiration** : yeux 88×120 au lieu de 104×148, écart 140, regard
    ±56/±84 px (toute la surface) ; respiration organique (inspiration plus courte que
    l'expiration, chaque souffle tiré, plus vive en conversation), visible en taille et en
    hauteur. Défaut latent trouvé et corrigé : un œil à moins d'un demi-pixel de sa place en fin
    de chute dépassait de 18 px (`fall_to`).
  - **F2, phases** : nouvel état `EYES_STARTING` (« Initialisation… » : réveil en histoire, regards
    ensommeillés de chaque côté, clignement lourd, ouverture « oh ! », sourire, prêt) ; attente
    de session (« Patiente un peu… ») : regard en haut d'un côté puis de l'autre, avec un bond
    d'impatience animé à la manière des animateurs (accroupi, saut étiré, réception écrasée) ;
    LIA parle : regard tenu sur la personne, visage soulevé par la voix, clignement en fin de
    phrase.
  - **F3, expressivité** : mesures d'abord (la parole ne bougeait les yeux que de 2-3 px par
    syllabe). Mouvements portés à un sixième de la hauteur d'un œil au moins (bond, hochement,
    « non », balancement), écrasement doublé, accent de la voix qui « bat » le visage (12 px),
    écoute penchée vers la personne et souriante, consultation générique en pulsation (« ça
    travaille ») au lieu d'une orbite trop proche de la réflexion, émotions accentuées dans le
    registre carré. Distinction des états relevée de 1 à 2 (deux seuils perceptibles), mesurée
    aussi sur le rythme (vitesse de changement de taille, de hauteur) : les 14 états à 2,09 au
    moins les uns des autres.
  - **F4, gyroscope** (QMI8658 : CTRL3 0x66 = ±1024 °/s à 125 Hz, CTRL7 0x03, mesures depuis
    0x3B, d'après le pilote qmi8658 d'ESPHome) : module `inputs/rotation` (décalage appris à
    l'arrêt puis suivi, jamais pris d'une rotation lente, bruit coupé en douceur, tournoiement =
    300° en ~0,8 s → vertige) ; réflexe de stabilisation du regard (pivoté vers sa droite,
    l'appareil regarde à gauche d'autant, 40° = toute la course, retour en ~1,8 s ; renversé en
    arrière, il regarde en bas ; un doigt posé tourne avec l'appareil : le regard reste sur lui).
    **Le sens des axes du gyroscope est déduit des axes mesurés de l'accéléromètre, non encore
    vérifié sur l'appareil** : le journal `inputs:` porte désormais `gyro=ready|learning` et
    `peak_dps=(tip,turn,spin)` signés, à lire en tournant l'appareil (`board_pins.h`). L'inertie
    « gélatine » n'est pas ajoutée : la chute des yeux la donne déjà, appareil à plat.
  - **G, compteur d'écoute** : « 2:07 » discret (lumière 120/255) à gauche du point vert, chiffres à
    chasse fixe (aucun décalage), fondu de 0,4 s, se déplace avec le point (jamais d'image fixe),
    caché sous la carte d'état ; part quand la session devient « live ». Le simulateur, sans
    bibliothèque d'entrées-sorties, a refusé `snprintf` : formatage à la main.
  Tests PC : 36 fichiers verts ; mutations F1 7/7, F4 12/12, G 7/7 tuées par le bon test (deux
  trous de test trouvés ainsi et comblés). Micrologiciel construit (52 % de la partition libre),
  **non flashé**. Reste : flasher au feu vert du propriétaire, vérifier le sens du gyroscope,
  reproduire le redémarrage et lire le vidage.
- **2026-12-17 (matin, avec le propriétaire)** : redémarrage corrigé, billes, spirales ; volume
  essayé puis retiré.
  - **Redémarrage en repassant en écoute inactive** (reproduit par le propriétaire, version
    4348db7b) : le vidage nomme `lk_peer_pub` (InstrFetchProhibited, PC 0x2c, pile
    `peer_prepare_connection` ← `peer_main_loop` ← `peer_task`). La salle était détruite alors
    qu'un pair se reconstruisait après la fermeture DTLS distante : `livekit_room_close` est
    asynchrone et `peer_destroy` libère un pair sans arrêter sa tâche. Correctif : `close_room`
    attend l'état DISCONNECTED ou FAILED (`VOICE_ROOM_CLOSE_WAIT_MS`, sondé toutes les
    `VOICE_ROOM_CLOSE_POLL_MS`) avant de détruire, et `port/peer_guard.c` enveloppe
    `peer_destroy` (`--wrap`, vérifié par objdump) pour déconnecter le pair d'abord. Les journaux
    des modules AGENT et `livekit_peer.pub|sub` passent en WARN : ils imprimaient les
    identifiants TURN, le SDP et l'adresse publique. Flashé (1029ed72), propriétaire : « test
    fait, ça fonctionne ».
  - **Billes** (« la réaction est trop lente… deux billes sur un plateau, je bouge le plateau,
    elles bougent avec le mouvement ») : réflexe de stabilisation du regard et compensation
    d'inclinaison retirés. La posture de repos n'est apprise qu'à l'arrêt, debout ou à plat
    (jamais sur un côté) ; debout, les yeux roulent le long d'une étagère, à plat sur un
    plateau. Une poussée les laisse en arrière, un tournoiement ou une bascule les écarte
    (force centrifuge). Chute à 13 000 px/s² par g (au lieu de 5 000, « des billes dans du
    sirop »).
  - **Spirales du vertige** : elles tanguent en huit pendant tout le vertige, qu'il vienne d'un
    vrai tournoiement ou d'un cercle du doigt.
  - **Volume** (corps gris à 86 %, ombre en bas, reflet en haut à droite) : flashé (0a0d24b4).
    **Redémarrage en pleine écoute** : chien de garde des tâches, IDLE1 (cœur 1) affamé 8 s, la
    tâche en cours était `aenc_0` (l'encodeur de la voix). Mesuré : dessin d'une image de 1,5 à
    3,3 ms au repos (+11 % du cœur 1 à 60 images/s), davantage quand les yeux sont grands, sur le
    cœur où l'encodeur prend presque tout pendant que la personne parle. **Le propriétaire a
    décidé de retirer le volume** ; retiré (code, constantes, tests, simulateur), les deux tests
    qu'il avait changés sont revenus à leur forme d'origine.
  - **Leçon** : tout coût ajouté au dessin des yeux se mesure sur l'appareil dans le pire état
    (grands yeux, la personne qui parle) avant de proposer un flash. La marge du cœur 1 pendant
    la parole est mince et n'est pas mesurée.
  - **Mesure en conversation** (5a1b99c2, sans volume, ~70 s) : cœur 1 = dessin 42-43 %,
    encodeur 32-35 %, libre 20-22 % ; une voix continue (46-50 % d'encodage au banc) la ramène
    vers 3-5 %. Protection approuvée (« top ! ») : cadence d'affichage à 30 images/s quand le
    cœur 1 sature.
  - **Son plus fort** (« le son à 100 % n'est pas assez fort ») : le 100 % s'arrêtait au codec
    70 (DAC à -11,5 dB : le pilote ajoute 3,6 dB pour un amplificateur en 5 V), borne du duplex
    intégral (l'écho écrêtait l'entrée analogique du micro). En semi-duplex, l'écho est remplacé
    par du silence avant le frontal : `VOICE_VOLUME_CODEC_MAX` 93 = DAC à 0 dB, +11,5 dB sans gain
    sur les crêtes de la voix. À entendre : distorsion au maximum, et l'agent qui entendrait ses
    propres derniers mots (l'écho de la pièce dure plus longtemps ; `VOICE_TURN_TAIL_MS` 400).
    Flashé (68cfff98), pas encore écouté.
  - **Cadence d'affichage** (`display_out/cadence`, règle pure testée sur PC, 12 mutants sur 12
    tués) : toutes les 500 ms, la tâche de dessin lit le temps de la tâche inactive du cœur 1
    (`ulTaskGetIdleRunTimeCounterForCore`) et le sien (`vTaskGetInfo`), même horloge que le
    recensement. Sous 15 % de cœur libre, 30 images/s ; retour à 60 quand le plein rythme
    laisserait 20 % (le dessin y prendrait d'autant plus), pas avant 3 s. Le mouvement ne
    dépend pas de la cadence (ressorts exacts, chute par pas de 4 ms). Journal : `slow=` images
    au rythme lent, `changes=` changements. Construit (848eea6b), à flasher au feu vert ; preuve
    attendue : une session où la personne parle longtemps (`slow` > 0, cœur 1 libre ≥ 15 %).
  - **« Refusé par LIA » à chaque écoute (8 h 23, 8 h 26)** : `open: unreadable, status 0,
    0 bytes, 2607 ms (ESP_ERR_INVALID_SIZE)` : la réponse d'ouverture dépasse les 16 Ko du
    tampon (`NET_HTTP_MAX_BODY_BYTES`), alors qu'elle faisait 4 218 octets à 7 h 44 ; `GET /config`
    répondait 200 six secondes avant. L'appareil parle à la production (aucune requête dans les
    journaux de l'API de dev). Le journal ne disait ni le statut ni la taille annoncée : il les dit
    désormais (`the answer announced N bytes … signed by LIA` ou non), le statut ne servant au
    reste de l'appareil que pour une réponse lue entière (sinon une page 403 trop longue d'un
    intermédiaire afficherait « Clé refusée »). Construit (e44bd7d8, avec la cadence et le son).
    Cause côté LIA ou réseau À ÉTABLIR (journaux de production, au feu vert du propriétaire).
  Tests PC : 36 fichiers verts ; mutations billes et spirales 9/9 tuées. Micrologiciel sans
  volume construit (52 % libre), **flash au feu vert du propriétaire**. Reste : vérifier le sens
  du gyroscope, mesurer la marge du cœur 1 pendant la parole ; proposition en attente : l'écran
  divise sa cadence par deux quand le cœur 1 sature, pour que la voix passe toujours d'abord.
- 2026-12-17 (soir) — **T14 fait, à la demande du propriétaire (« en anglais. GO et reprends bien
  les standards de l'application »).**
  - Ruling : découpage selon les standards de LIA (le précédent des coques mobiles) plutôt que
    `devices/companion/docs/01…07` et leurs jumeaux français : un `README` d'entrée dans
    `devices/companion/`, le guide dans `docs/guides/GUIDE_COMPANION_DEVICE.md` (carte, prérequis,
    réglage de LIA, configuration, compilation et flash, notice d'utilisation, pièges, dépannage
    et restauration du firmware d'usine), l'architecture dans
    `docs/technical/COMPANION_FIRMWARE.md`, le plan qualité déplacé dans
    `docs/technical/COMPANION_QUALITY.md` ; les trois sous `docs/` sont relus par les audits
    (liens, chemins, orphelins) et inscrits dans `docs/INDEX.md`. Anglais seulement (décision du
    propriétaire ; `doc_language.py` refuse un nouveau document en français). Coût si faux : un
    déplacement de fichiers.
  - Toute affirmation de la notice vérifiée dans le code : boutons, gestes et réactions
    (`director.c`), messages et codes de refus (`refusals.c`), carte d'état (« Last session »
    n'est pas encore remplie : dit tel quel), mode sans échec ; les valeurs désignées par leur
    constante, jamais recopiées.
  - Écarts au code trouvés en route et corrigés : deux renvois vers des documents jamais écrits
    (`CMakeLists.txt`, `tools/idf.ps1`), l'en-tête périmé de `main/app_main.c` (« no voice yet »).
  - Écart à la spécification dit, non corrigé : le redémarrage au repos sous un seuil de mémoire
    et le redémarrage de maintenance nocturne (§ 6.10) ne sont pas construits — risque R10 du plan
    qualité.
  - Relecture à froid de l'architecture, chaque nom cité retrouvé dans le code : sept écarts de
    ma première rédaction corrigés — deux tâches réelles manquaient (`voice_afe`, `lia_check`) et
    `voice_ws` est la tâche du client WebSocket ; l'ordre de la file (un crédit d'abord, puis
    recherches, tours, prolongation, fin) ; le bus I2C partagé par le pilote d'ESP-IDF (qui
    sérialise), pas réservé à `sense` ; le dessin des yeux (flou exact par colonne, pas des
    segments par ligne) ; la priorité du metteur en scène ; un plafond glissant (pas « illimité »)
    ; l'horloge réécrite par le réseau. `task lint:docs:preview` vert (0 lien cassé, 0 chemin
    périmé, 0 orphelin, 0 document français nouveau) ; firmware recompilé après les commentaires
    (code 0).
- 2026-12-17 (nuit) — **Revue adverse après « es-tu pleinement satisfait ? » : NON, et pourquoi.**
  Ma réponse précédente avait « signalé sans corriger » un défaut (la ligne « Last session ») et
  qualifié de « rien ne presse » deux étapes du plan approuvé jamais faites (T12, étapes 3 et 4),
  contre la consigne du propriétaire (un défaut identifié se corrige dans le lot). Corrigé :
  - **T12 étapes 3 et 4** (`sys/upkeep`, pur, 65 vérifications) : redémarrage au repos quand la
    mémoire interne reste sous ses planchers (`UPKEEP_LOW_READINGS` lectures de suite), une fois
    par nuit à `UPKEEP_NIGHT_MINUTE` ou dès le repos dans sa fenêtre ; jamais en session, au
    démarrage, à moins de `UPKEEP_QUIET_MS` d'un toucher, ni peu après un démarrage.
  - **Démarrage discret** (`crash_guard`, marque mémoire changée « LIAC » → « LIAD ») : un
    redémarrage d'entretien est propre et sa suite n'affiche ni « Initialisation… » ni yeux qui
    s'éveillent, seulement l'état que veut l'heure.
  - **« Last session »** remplie (`listening` dit une fois au repos comment la tentative a fini et
    combien de temps la voix était là, fermeture à part ; `last_session` l'empaquette en un mot
    atomique et l'écrit comme la carte le montre, caractères entiers seulement).
  - **Défaut trouvé en route** : un plafond glissant non prolongé à temps ne fermait jamais la
    session (mon test d'origine l'affirmait), alors que la spécification dit « comme le
    navigateur », qui termine à l'échéance ; LIA refuse une prolongation après l'échéance
    (`session_expired`) : la voix continuait, facturée sur la clé de la personne, sans session
    chez LIA. Corrigé (test rouge vu, puis vert).
  - **Notice corrigée** : « Starting up… » (chaque démarrage, pas seulement BOOT trop tôt),
    « Hold on… » (l'ouverture), « Restarting… » ajouté, « — » (pas « … ») pour l'inconnu,
    compteur en anglais « €0.0450 / €2.00 », billes, modèles parlés (GPT-Live non), extinction
    par appui très long retirée (jamais mesurée).
  - Preuves : 47 fichiers de tests PC verts ; 24 mutants sur 24 tués (trois tests durcis avant) ;
    firmware `6ca4aa0a` construit sans avertissement (51 % libres), ELF archivé.
  - Ruling : les planchers mémoire sont DÉRIVÉS (deux fois la plus grande pile qu'une session prend
    d'un seul tenant ; la réserve interne plus le besoin d'une session), pas mesurés au point de
    rupture. Coût si faux : un redémarrage de trop (borné à un par `UPKEEP_MEMORY_AFTER_MS`, dit
    dans le journal) ou un filet trop bas.
  - Ruling : la dernière session vit en RAM (depuis le démarrage, « — » après un redémarrage, la
    nuit comprise). Coût si faux : la carte du matin dit « — ».
  - Ruling : pas d'entretien en mode sans échec (pas d'horloge sans réseau, et une relance
    nocturne rallumerait l'écran par des plantages chaque nuit si le défaut demeure). Coût si
    faux : un appareil en mode sans échec attend qu'on le redémarre.
  - Reste : **flash au feu vert du propriétaire** ; rien de cela n'a tourné sur l'appareil (R10,
    R11 du plan qualité).
- 2026-12-17 (nuit, suite) — **Deuxième « es-tu pleinement satisfait ? » : la revue trouve
  encore deux défauts, d'un lot antérieur, tous deux de la classe « argent ».**
  - Une session reprise ailleurs (`session_not_found` à une prolongation ou à un crédit) fermait
    sans envoyer sa fin à la porte ; or seule la réponse d'une fin libère le client de la porte
    (`session_open`) : chaque appui suivant répondait « Déjà en conversation » jusqu'au
    redémarrage. Corrigé : la fin part toujours, issue `superseded`, comme la page l'envoie.
  - La page ferme une session disparue sur une recherche, un tour, une prolongation (et sur la
    poussée du serveur) ; l'appareil seulement sur une prolongation ou un crédit. Corrigé : une
    porte (`door_session_gone`, rappel `on_session_gone`) après les quatre appels de session. Ce
    qui reste dit (R12) : rien n'est poussé à l'appareil.
  - Aussi : `session_expired` à l'ouverture disait « Reprise ailleurs » → « Temps écoulé » ;
    quatre lignes de plus de 100 colonnes ramenées.
  - Preuves : 47 fichiers de tests PC verts, 5 mutants sur 5 tués, firmware construit sans
    avertissement (51 % libres).
  - **Flashé** (feu vert du propriétaire, « ok, branché ») : `6ca4aa0a`, sauvegarde d'usine
    revérifiée, empreintes d'écriture vérifiées. Démarrage propre : mode normal, réseau et voix
    démarrés, LIA répond en 18 s (contrat 2), RAM interne 92,8 Ko libres dont 51 Ko d'un seul
    tenant (planchers 48 et 16 Ko).
  - **Prouvé par le propriétaire** sur `6ca4aa0a` : la dernière session sur la carte ; une
    session terminée depuis la page Live web se ferme en « Reprise ailleurs » et BOOT rouvre.
    Restent non vus sur l'appareil : le redémarrage de nuit et celui pour la mémoire (R10), la
    fin d'un plafond glissant (R11).
